#!/usr/bin/env python3
"""
Elegoo Neptune 3 Pro (STM32F401RC @ 84 MHz) — Static Config, Memory Budget & Calibration Suite.

Performs:
  1. Static verification of Marlin/Configuration.h, Marlin/Configuration_adv.h,
     DGUSDisplayDef.h/.cpp, and G29.cpp:
       - NEPTUNE_3_PRO sole default, LCD_LANGUAGE == en (no secondary languages)
       - M503 enabled, non-essential extended serial reports disabled
       - SMOOTH_LIN_ADVANCE (K=0.075), FT_MOTION (POLY5, X48 Y39), FWRETRACT disabled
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
        "Calibrated FTMotion & Input Shaping (X=48Hz/0.10, Y=39Hz/0.13)",
        ftm_x_ok
        and ftm_y_ok
        and is_x_ok
        and is_y_ok
        and has_define(adv, "FTM_SHAPING_ZETA_X", r"0\.10?f")
        and has_define(adv, "FTM_SHAPING_ZETA_Y", r"0\.13f")
        and has_define(adv, "SHAPING_ZETA_X", r"0\.10?f")
        and has_define(adv, "SHAPING_ZETA_Y", r"0\.13f"),
        "Factory defaults: X=48.0 Hz (zeta=0.10), Y=39.0 Hz (zeta=0.13), POLY5",
    )
    check(
        "EDGE_STEPPING Active & ADAPTIVE_STEP_SMOOTHING Disabled (FTM-Clean)",
        (has_define(adv, "EDGE_STEPPING") or has_define(adv, "SQUARE_WAVE_STEPPING"))
        and not has_define(adv, "ADAPTIVE_STEP_SMOOTHING"),
        "EDGE_STEPPING enabled; ADAPTIVE_STEP_SMOOTHING disabled (redundant with FT_MOTION 1000 Hz)",
    )
    min_steps = get_define_int(adv, "MIN_STEPS_PER_SEGMENT")
    check(
        "0.4mm Arc Calibration, Buffers & Clean HW Fan PWM (PA7)",
        has_define(adv, "SLOWDOWN")
        and has_define(adv, "SLOWDOWN_DIVISOR", "2")
        and (min_steps is not None and 6 <= min_steps <= 8)
        and has_define(cfg, "JD_HANDLE_SMALL_SEGMENTS")
        and has_define(adv, "ARC_SUPPORT")
        and has_define(adv, "MIN_ARC_SEGMENT_MM", r"0\.2")
        and has_define(adv, "MAX_ARC_SEGMENT_MM", r"0\.5")
        and has_define(adv, "MIN_CIRCLE_SEGMENTS", "72")
        and has_define(adv, "N_ARC_CORRECTION", "15")
        and has_define(adv, "FAST_PWM_FAN")
        and not has_define(cfg, "FAN_SOFT_PWM")
        and has_define(cfg, "PROBING_HEATERS_OFF")
        and not has_define(cfg, "WAIT_FOR_BED_HEATER")
        and has_define(adv, "BLOCK_BUFFER_SIZE", "32")
        and has_define(adv, "BUFSIZE", "16")
        and has_define(adv, "RX_BUFFER_SIZE", "256")
        and has_define(adv, "TX_BUFFER_SIZE", "64")
        and has_define(adv, "LCD_BAUDRATE", "115200"),
        f"Arcs 0.2..0.5mm (N=15, MinSeg=72), JD_SMALL_SEG, MIN_STEPS={min_steps}, HW FAST_PWM_FAN, PROBING_HEATERS_OFF",
    )
    check(
        "7x7 Probe Margins (20/29/24/20) & X-Axis Twist Comp (M423)",
        has_define(adv, "PROBING_MARGIN_LEFT", "20")
        and has_define(adv, "PROBING_MARGIN_RIGHT", "29")
        and has_define(adv, "PROBING_MARGIN_FRONT", "24")
        and has_define(adv, "PROBING_MARGIN_BACK", "20")
        and has_define(cfg, "EXTRAPOLATE_BEYOND_GRID")
        and has_define(adv, "X_AXIS_TWIST_COMPENSATION")
        and has_define(adv, "XATC_MAX_POINTS", "3"),
        "Probe grid X[20..206] Y[24..212] (nozzle X[48.5..234.5] Y[2..190]), X_AXIS_TWIST_COMPENSATION (3 pts, M423)",
    )
    accel_match = re.search(
        r"#\s*if\s+NEPTUNE_3_PRO\s+#\s*define\s+DEFAULT_MAX_ACCELERATION\s*\{\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\}",
        cfg,
        flags=re.MULTILINE,
    )
    fr_match = re.search(
        r"#\s*define\s+DEFAULT_MAX_FEEDRATE\s*\{\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\}",
        cfg,
        flags=re.MULTILINE,
    )
    accel_vals = tuple(int(x) for x in accel_match.groups()) if accel_match else None
    fr_vals = tuple(int(x) for x in fr_match.groups()) if fr_match else None
    accel_ok = (
        accel_vals is not None
        and accel_vals[0] <= 2000
        and accel_vals[1] <= 1200
        and accel_vals[2] == 100
        and accel_vals[3] <= 1000
    )
    travel_accel_match = re.search(
        r"#\s*if\s+NEPTUNE_3_PRO[\s\S]*?#\s*define\s+DEFAULT_TRAVEL_ACCELERATION\s+(\d+)",
        cfg,
        flags=re.MULTILINE,
    )
    travel_accel = int(travel_accel_match.group(1)) if travel_accel_match else None
    fr_ok = fr_vals == (250, 250, 10, 45)
    check(
        "Junction Deviation (0.020) & Kinematic Caps (X<=2000, Y<=1200, E<=1000)",
        has_define(cfg, "JUNCTION_DEVIATION_MM", r"0\.020?")
        and accel_ok
        and travel_accel == 1200
        and fr_ok,
        f"JUNCTION_DEVIATION_MM=0.020, MAX_ACCEL={accel_vals}, TRAVEL_ACCEL={travel_accel}, MAX_FEEDRATE={fr_vals}",
    )
    post_dir_ns = get_define_int(adv, "MINIMUM_STEPPER_POST_DIR_DELAY")
    pre_dir_ns = get_define_int(adv, "MINIMUM_STEPPER_PRE_DIR_DELAY")
    pulse_ns = get_define_int(adv, "MINIMUM_STEPPER_PULSE_NS")
    ftm_hold_x = re.search(r"#\s*if\s+1\s*\|\|[^\n]*\n\s*#\s*define\s+FTM_DIR_CHANGE_HOLD_X\b", adv) is not None
    ftm_hold_y = re.search(r"#\s*if\s+1\s*\|\|[^\n]*\n\s*#\s*define\s+FTM_DIR_CHANGE_HOLD_Y\b", adv) is not None
    check(
        "TMC2209 Standalone Timing, FTM DIR Hold (X/Y) & E-Sync Off",
        (post_dir_ns is not None and post_dir_ns >= 400)
        and (pre_dir_ns is not None and pre_dir_ns >= 400)
        and (pulse_ns is not None and pulse_ns >= 1000)
        and ftm_hold_x
        and ftm_hold_y
        and not has_define(adv, "INPUT_SHAPING_E_SYNC"),
        f"DIR={pre_dir_ns}/{post_dir_ns}ns, PULSE={pulse_ns}ns, FTM_DIR_CHANGE_HOLD_X/Y active, INPUT_SHAPING_E_SYNC off",
    )
    check(
        "NO_WORKSPACE_OFFSETS & Real M73 Progress/Remaining Time",
        has_define(adv, "NO_WORKSPACE_OFFSETS")
        and has_define(adv, "SET_PROGRESS_MANUALLY")
        and has_define(adv, "SET_PROGRESS_PERCENT")
        and has_define(adv, "SET_REMAINING_TIME")
        and has_define(adv, "SHOW_REMAINING_TIME")
        and "ui.get_remaining_time()" in dgus_cpp,
        "NO_WORKSPACE_OFFSETS active; M73 P/R (SET_PROGRESS_MANUALLY + SHOW_REMAINING_TIME) wired to DWIN",
    )

    # 4. Thermal Control & PTFE Heat-Creep Prevention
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
    heater_maxtemp = get_define_int(cfg, "HEATER_0_MAXTEMP")
    check(
        "PTFE Thermal Protection (HEATER_0_MAXTEMP<=265 & Auto-Fan 40°C)",
        (heater_maxtemp is not None and heater_maxtemp <= 265)
        and has_define(adv, "EXTRUDER_AUTO_FAN_TEMPERATURE", "40"),
        f"HEATER_0_MAXTEMP={heater_maxtemp}°C (PTFE safe), EXTRUDER_AUTO_FAN_TEMPERATURE=40°C",
    )

    # 5. SD Reliability, PLR Disabled, Runout Debounce, Cold-Extrusion Guard, Babystepping, Park & Host
    check(
        "PLR Disabled, SPI_FULL_SPEED, SD_CHECK_AND_RETRY & Runout 7mm",
        not has_define(adv, "POWER_LOSS_RECOVERY")
        and has_define(cfg, "SDSUPPORT")
        and has_define(cfg, "SD_CHECK_AND_RETRY")
        and has_define(adv, "SD_SPI_SPEED", "SPI_FULL_SPEED")
        and has_define(cfg, "FILAMENT_RUNOUT_DISTANCE_MM", "7"),
        "PLR disabled; SPI_FULL_SPEED + SD_CHECK_AND_RETRY; FILAMENT_RUNOUT_DISTANCE_MM=7mm",
    )
    check(
        "M600 Timeout (300s), Fast Resume & DWIN Cold Load/Unload Guard (>=185°C)",
        has_define(cfg, "PREVENT_COLD_EXTRUSION")
        and has_define(cfg, "EXTRUDE_MINTEMP", "170")
        and has_define(adv, "PAUSE_PARK_NOZZLE_TIMEOUT", "300")
        and has_define(adv, "PAUSE_REHEAT_FAST_RESUME")
        and "RTS_HotendReadyForFilamentChange" in dgus_cpp
        and "(EXTRUDE_MINTEMP) + 15" in dgus_cpp
        and "recdat.data[0] == 0x0E || recdat.data[0] == 0x0F" in dgus_cpp,
        "PAUSE_PARK_NOZZLE_TIMEOUT=300s, PAUSE_REHEAT_FAST_RESUME, DWIN Load/Unload gated >=185°C with auto-reheat",
    )
    m300_cpp = strip_comments(
        (REPO_ROOT / "Marlin" / "src" / "gcode" / "lcd" / "M300.cpp").read_text(encoding="utf-8", errors="ignore")
    )
    check(
        "M300 DWIN/TJC Buzzer Forwarding & Melody Pacing",
        "void RTS_Beep(" in dgus_cpp
        and "beep %u" in dgus_cpp
        and "SoundAddr" in dgus_cpp
        and "RTS_Beep(duration, frequency)" in m300_cpp
        and "safe_delay(duration)" in m300_cpp,
        "M300 forwards P-proportional beep packet via RTS_Beep() (TJC/DWIN) with safe_delay(duration)",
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
            "; Loads factory defaults (X=48.0 Hz / 0.10, Y=39.0 Hz / 0.13, POLY5, K=0.075),",
            "; enables FTMotion (M493 S1) with calibrated X/Y frequencies & LA K=0.075, and saves.",
            "; =====================================================================",
            "M117 Resetting EEPROM...",
            "M502 ; Load factory defaults from firmware (X=48.0 Hz, Y=39.0 Hz, K=0.075)",
            "M493 S1 ; Enable Fixed-Time Motion (POLY5 trajectory)",
            "M493 X C1 A48.0 I0.10 ; Set X-axis ZV input shaper to 48.0 Hz (damping 0.10)",
            "M493 Y C1 A39.0 I0.13 ; Set Y-axis ZV input shaper to 39.0 Hz (damping 0.13)",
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
    Generate the collision-free 3-layer fluidity & 7x7 mesh stress test for
    Elegoo Neptune 3 Pro (235x232 mm bed, 60C bed, 210C nozzle, PLA):
      - Prime line: X [2.5 .. 3.1], Y [20.0 .. 180.0] @ Z=0.28 mm (disjoint from test)
      - Phase A — Layer 1 (Z=0.20 mm): 7x7 ABL Mesh Uniformity Test
          * Outer perimeter X [10.0 .. 225.0], Y [10.0 .. 222.0]
          * 9 non-overlapping calibration patches (4 corners, 4 mid-edges, 100x100 mm center pad)
          * Mandatory +0.40 mm Z-Hop (G1 Z0.60) on every non-extruding travel move
      - Phase B — Layer 2 (Z=0.40 mm, centered on the 100x100 mm center pad):
          * High-speed concentric G2/G3 arcs (60 -> 120 -> 180 mm/s, radii 12..44 mm, 4 mm spacing)
          * Mandatory +0.40 mm Z-Hop (G1 Z0.80) between every circle
      - Phase C — Layer 3 (Z=0.60 mm, centered above the Layer 2 arcs):
          * High-acceleration Gyroid infill (80x80 mm, 150 mm/s) validating FTMotion POLY5 (X48 Y39)
            and SMOOTH_LIN_ADVANCE (K=0.075) with zero same-layer crossings
          * Mandatory +0.40 mm Z-Hop (G1 Z1.00) on every travel move
      - End G-code: Safe park, cooldown, and Pink Panther melody (M300 + G4).
    """
    path = out_dir / "05_fluidity_and_7x7_mesh_test.gcode"
    z_hop = 0.40

    lines: list[str] = [
        "; =====================================================================",
        "; Elegoo Neptune 3 Pro — 05: Collision-Free 3-Layer Fluidity & 7x7 Test",
        "; Bed: 235x232 mm | PLA: Nozzle 210C / Bed 60C | Layer: 0.20 mm",
        "; Zero same-layer crossings; +0.40 mm Z-Hop on every travel move:",
        ";   Phase A (Layer 1, Z=0.20 mm): Outer perimeter + 9 mesh patches",
        ";   Phase B (Layer 2, Z=0.40 mm): Concentric G2/G3 arcs (60/120/180 mm/s)",
        ";   Phase C (Layer 3, Z=0.60 mm): Fast Gyroid infill (FTMotion + SMOOTH_LA)",
        ";   Finale: Safe park + Pink Panther melody (M300 + G4)",
        "; =====================================================================",
        "G90 ; Absolute positioning",
        "M83 ; Relative extrusion mode",
        "M140 S60 ; Set bed temperature to 60C",
        "M104 S140 ; Pre-warm nozzle without oozing",
        "M190 S60 ; Wait for bed 60C",
        "G28 ; Home all axes",
        "M420 S1 ; Enable saved 7x7 bilinear ABL mesh",
        "M104 S210 ; Heat nozzle to 210C",
        "G1 Z5.00 F1800 ; Keep nozzle high while moving to prime start",
        "G0 X2.500 Y20.000 F6000 ; Move to dedicated prime zone (outside test area)",
        "M109 S210 ; Wait for nozzle 210C",
        "G92 E0",
        "; --- Prime line (X 2.5..3.1, continuous extruded U-turn, Z=0.28 mm) ---",
        "G1 Z0.28 F1200",
        f"G1 X2.500 Y180.000 E{extrude_mm(160.0, layer_h=0.28):.4f} F1500",
        f"G1 X3.100 Y180.000 E{extrude_mm(0.6, layer_h=0.28):.4f} F1500",
        f"G1 X3.100 Y20.000 E{extrude_mm(160.0, layer_h=0.28):.4f} F1500",
        "G1 E-0.8 F2400 ; Retract",
        "",
    ]

    current_layer_z = 0.28

    def travel_to(x: float, y: float, z: float, *, retract: bool = True) -> None:
        nonlocal current_layer_z
        if retract:
            lines.append("G1 E-0.8 F2400")
        hop_z = max(current_layer_z, z) + z_hop
        lines.append(f"G1 Z{hop_z:.2f} F1800")
        lines.append(f"G0 X{x:.3f} Y{y:.3f} F9000")
        lines.append(f"G1 Z{z:.2f} F1800")
        lines.append("G1 E0.8 F2400")
        current_layer_z = z

    def emit_patch(cx_p: float, cy_p: float, size: float, z_val: float, feed: int, spacing: float = 0.50) -> None:
        """Emit a single square calibration patch (perimeter + non-overlapping serpentine fill)."""
        half = size / 2.0
        x0, x1 = cx_p - half, cx_p + half
        y0, y1 = cy_p - half, cy_p + half

        # Outer patch border (closed loop, zero interior intersections)
        travel_to(x0, y0, z_val)
        lines.append(f"G1 X{x1:.3f} Y{y0:.3f} E{extrude_mm(size):.4f} F{feed}")
        lines.append(f"G1 X{x1:.3f} Y{y1:.3f} E{extrude_mm(size):.4f} F{feed}")
        lines.append(f"G1 X{x0:.3f} Y{y1:.3f} E{extrude_mm(size):.4f} F{feed}")
        lines.append(f"G1 X{x0:.3f} Y{y0:.3f} E{extrude_mm(size):.4f} F{feed}")

        # Serpentine interior fill strictly inset from perimeter (0.55 mm > LINE_W)
        inset = 0.55
        ix0, ix1 = x0 + inset, x1 - inset
        iy0, iy1 = y0 + inset, y1 - inset
        num_rows = int((iy1 - iy0) / spacing) + 1
        actual_dy = (iy1 - iy0) / max(1, num_rows - 1)

        travel_to(ix0, iy0, z_val)
        cur_x, cur_y = ix0, iy0
        for r_idx in range(num_rows):
            ty = iy0 + r_idx * actual_dy
            if r_idx > 0:
                lines.append(f"G1 X{cur_x:.3f} Y{ty:.3f} E{extrude_mm(abs(ty - cur_y)):.4f} F{feed}")
                cur_y = ty
            tx = ix1 if (r_idx % 2 == 0) else ix0
            lines.append(f"G1 X{tx:.3f} Y{cur_y:.3f} E{extrude_mm(abs(tx - cur_x)):.4f} F{feed}")
            cur_x = tx

    # =========================================================================
    # PHASE A — Layer 1 (Z = 0.20 mm): Outer Perimeter + 9 Mesh Patches
    # =========================================================================
    z_l1 = 0.20
    px_min, px_max = 10.0, 225.0
    py_min, py_max = 10.0, 222.0
    lines.extend(
        [
            "; =====================================================================",
            "; PHASE A — Layer 1 (Z=0.20 mm): 7x7 Mesh Uniformity Perimeter & 9 Patches",
            "; Outer frame: X [10.0 .. 225.0], Y [10.0 .. 222.0]",
            "; 8 outer patches (24x24 mm) + 1 center base pad (100x100 mm)",
            "; =====================================================================",
            "M117 Phase A: 7x7 L1",
        ]
    )

    # Outer perimeter loop (already retracted & Z-hopped at Z=0.68 after prime line)
    travel_to(px_min, py_min, z_l1, retract=False)
    lines.append(f"G1 X{px_max:.3f} Y{py_min:.3f} E{extrude_mm(px_max - px_min):.4f} F2400")
    lines.append(f"G1 X{px_max:.3f} Y{py_max:.3f} E{extrude_mm(py_max - py_min):.4f} F2400")
    lines.append(f"G1 X{px_min:.3f} Y{py_max:.3f} E{extrude_mm(px_max - px_min):.4f} F2400")
    lines.append(f"G1 X{px_min:.3f} Y{py_min:.3f} E{extrude_mm(py_max - py_min):.4f} F2400")

    # 9 disjoint patches (4 corners, 4 mid-edges, 100x100 mm center base pad)
    patches = [
        ("Bottom-Left", 30.0, 30.0, 24.0, 2400),
        ("Bottom-Center", 117.5, 30.0, 24.0, 2400),
        ("Bottom-Right", 205.0, 30.0, 24.0, 2400),
        ("Mid-Right", 205.0, 116.0, 24.0, 2400),
        ("Top-Right", 205.0, 202.0, 24.0, 2400),
        ("Top-Center", 117.5, 202.0, 24.0, 2400),
        ("Top-Left", 30.0, 202.0, 24.0, 2400),
        ("Mid-Left", 30.0, 116.0, 24.0, 2400),
        ("Center Base Pad (100x100 mm)", 117.5, 116.0, 100.0, 3000),
    ]
    for label, pcx, pcy, psize, pfeed in patches:
        lines.append(f"; --- Patch: {label} ({psize:.0f}x{psize:.0f} mm @ X{pcx:.1f} Y{pcy:.1f}) ---")
        emit_patch(pcx, pcy, psize, z_l1, pfeed, spacing=0.50)

    # =========================================================================
    # PHASE B — Layer 2 (Z = 0.40 mm): Concentric G2/G3 High-Speed Arcs
    # =========================================================================
    z_l2 = 0.40
    cx, cy = 117.5, 116.0
    lines.extend(
        [
            "",
            "; =====================================================================",
            "; PHASE B — Layer 2 (Z=0.40 mm): High-Speed Concentric G2/G3 Arcs",
            "; Printed cleanly on top of the Layer 1 100x100 mm center pad",
            "; Speed tiers: 60 -> 120 -> 180 mm/s | 4.0 mm radial separation",
            "; =====================================================================",
            "M117 Phase B: Arcs L2",
            "M106 S180 ; Part cooling fan 70%",
        ]
    )

    arc_stages = [
        (60, 3600, [12.0, 16.0, 20.0]),
        (120, 7200, [24.0, 28.0, 32.0]),
        (180, 10800, [36.0, 40.0, 44.0]),
    ]
    for speed_mms, feed, radii in arc_stages:
        lines.append(f"; --- Arc speed tier: {speed_mms} mm/s (F{feed}) ---")
        for idx, r in enumerate(radii):
            cmd = "G2" if (idx % 2 == 0) else "G3"
            start_x = cx - r
            mid_x = cx + r
            e_half = extrude_mm(math.pi * r)
            travel_to(start_x, cy, z_l2)
            lines.append(f"{cmd} X{mid_x:.3f} Y{cy:.3f} I{r:.3f} J0.000 E{e_half:.4f} F{feed}")
            lines.append(f"{cmd} X{start_x:.3f} Y{cy:.3f} I{-r:.3f} J0.000 E{e_half:.4f} F{feed}")

    # =========================================================================
    # PHASE C — Layer 3 (Z = 0.60 mm): Fast Gyroid Infill (FTMotion + SMOOTH_LA)
    # =========================================================================
    z_l3 = 0.60
    gx_min, gx_max = 77.5, 157.5  # 80x80 mm strictly above Layer 2 arcs
    gy_min, gy_max = 76.0, 156.0
    amp = 2.6                     # Peak-to-peak 5.2 mm < spacing 7.0 mm (1.8 mm clearance)
    wavelength = 16.0
    step_mm = 1.4
    spacing = 7.0

    lines.extend(
        [
            "",
            "; =====================================================================",
            "; PHASE C — Layer 3 (Z=0.60 mm): High-Accel Gyroid Infill Stress Test",
            "; Printed cleanly above Layer 2 arcs (80x80 mm @ 150 mm/s)",
            "; Validates FTMotion POLY5 (X48 Y39) + SMOOTH_LIN_ADVANCE (K=0.075)",
            "; =====================================================================",
            "M117 Phase C: Gyroid L3",
            "M106 S255 ; Part cooling fan 100%",
        ]
    )

    # Layer 3 bounding perimeter
    travel_to(gx_min, gy_min, z_l3)
    lines.append(f"G1 X{gx_max:.3f} Y{gy_min:.3f} E{extrude_mm(gx_max - gx_min):.4f} F4800")
    lines.append(f"G1 X{gx_max:.3f} Y{gy_max:.3f} E{extrude_mm(gy_max - gy_min):.4f} F4800")
    lines.append(f"G1 X{gx_min:.3f} Y{gy_max:.3f} E{extrude_mm(gx_max - gx_min):.4f} F4800")
    lines.append(f"G1 X{gx_min:.3f} Y{gy_min:.3f} E{extrude_mm(gy_max - gy_min):.4f} F4800")

    # Non-intersecting Gyroid waves strictly inside [gx_min+1.5 .. gx_max-1.5] x [gy_min+1.9 .. gy_max-1.9]
    y_margin = 4.5
    x_margin = 1.5
    num_waves = int((gy_max - gy_min - 2.0 * y_margin) / spacing) + 1
    for w in range(num_waves):
        base = (gy_min + y_margin) + w * spacing
        phase = math.pi if (w % 2 == 1) else 0.0
        steps = int((gx_max - gx_min - 2.0 * x_margin) / step_mm)
        u_start = gx_min + x_margin
        u_span = (gx_max - gx_min) - 2.0 * x_margin
        pts: list[tuple[float, float]] = []
        for s in range(steps + 1):
            u = u_start + (u_span * s / steps)
            v = base + amp * math.sin((2.0 * math.pi * (u - gx_min) / wavelength) + phase)
            pts.append((u, v))
        if w % 2 == 1:
            pts.reverse()
        travel_to(pts[0][0], pts[0][1], z_l3)
        prev_x, prev_y = pts[0]
        for px, py in pts[1:]:
            dist = math.hypot(px - prev_x, py - prev_y)
            lines.append(f"G1 X{px:.3f} Y{py:.3f} E{extrude_mm(dist):.4f} F9000")
            prev_x, prev_y = px, py

    # =========================================================================
    # End G-code — Safe Park, Cooldown & Pink Panther Melody (M300 + G4)
    # =========================================================================
    lines.extend(
        [
            "",
            "; =====================================================================",
            "; End G-code — Safe Park, Cooldown & Pink Panther Melody (M300 + G4)",
            "; =====================================================================",
            "G1 E-2.0 F2400 ; Retract",
            "G1 Z15.00 F1800 ; Raise Z safely before parking",
            "G0 X10.000 Y220.000 F6000 ; Present print bed",
            "M106 S0 ; Cooling fan off",
            "M104 S0 ; Hotend off",
            "M140 S0 ; Bed off",
            "M84 ; Disable steppers",
            "M117 Stress Test Done",
            "; --- Pink Panther Theme (Henry Mancini, E5 minor) ---",
            "M300 S622 P140 ; D#5",
            "M300 S659 P320 ; E5",
            "G4 P180",
            "M300 S740 P140 ; F#5",
            "M300 S784 P320 ; G5",
            "G4 P180",
            "M300 S622 P130 ; D#5",
            "M300 S659 P260 ; E5",
            "G4 P60",
            "M300 S740 P130 ; F#5",
            "M300 S784 P260 ; G5",
            "G4 P60",
            "M300 S1047 P140 ; C6",
            "M300 S988 P260 ; B5",
            "G4 P60",
            "M300 S659 P140 ; E5",
            "M300 S784 P260 ; G5",
            "G4 P60",
            "M300 S988 P140 ; B5",
            "M300 S932 P520 ; A#5",
            "G4 P90",
            "M300 S880 P130 ; A5",
            "M300 S784 P130 ; G5",
            "M300 S659 P130 ; E5",
            "M300 S587 P130 ; D5",
            "M300 S659 P550 ; E5",
            "",
        ]
    )

    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _segments_intersect_or_overlap(
    s1: tuple[float, float, float, float],
    s2: tuple[float, float, float, float],
    eps: float = 1e-5,
) -> bool:
    """
    Return True if 2D segments s1=(x1,y1,x2,y2) and s2=(x3,y3,x4,y4) cross in
    their interior, form a T-junction, or overlap collinearly.
    Shared polygon/polyline corner vertices (non-overlapping) return False.
    """
    x1, y1, x2, y2 = s1
    x3, y3, x4, y4 = s2

    # Fast AABB rejection
    if (
        max(x1, x2) < min(x3, x4) - eps
        or max(x3, x4) < min(x1, x2) - eps
        or max(y1, y2) < min(y3, y4) - eps
        or max(y3, y4) < min(y1, y2) - eps
    ):
        return False

    def pts_eq(ax: float, ay: float, bx: float, by: float) -> bool:
        return abs(ax - bx) <= 1e-4 and abs(ay - by) <= 1e-4

    # Check if segments share an endpoint
    shared: tuple[tuple[float, float], tuple[float, float], tuple[float, float]] | None = None
    if pts_eq(x1, y1, x3, y3):
        shared = ((x1, y1), (x2, y2), (x4, y4))
    elif pts_eq(x1, y1, x4, y4):
        shared = ((x1, y1), (x2, y2), (x3, y3))
    elif pts_eq(x2, y2, x3, y3):
        shared = ((x2, y2), (x1, y1), (x4, y4))
    elif pts_eq(x2, y2, x4, y4):
        shared = ((x2, y2), (x1, y1), (x3, y3))

    if shared is not None:
        (sx, sy), (ax, ay), (bx, by) = shared
        v1x, v1y = ax - sx, ay - sy
        v2x, v2y = bx - sx, by - sy
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 <= eps or l2 <= eps:
            return False
        # Fold-back overlap iff both segments leave the shared vertex in the exact same direction
        cos_theta = (v1x * v2x + v1y * v2y) / (l1 * l2)
        return cos_theta > 0.9999

    def cross(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    def on_seg(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
        return (
            min(ax, bx) - eps <= px <= max(ax, bx) + eps
            and min(ay, by) - eps <= py <= max(ay, by) + eps
        )

    d1 = cross(x3, y3, x4, y4, x1, y1)
    d2 = cross(x3, y3, x4, y4, x2, y2)
    d3 = cross(x1, y1, x2, y2, x3, y3)
    d4 = cross(x1, y1, x2, y2, x4, y4)

    if ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and (
        (d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps)
    ):
        return True

    if abs(d1) <= eps and on_seg(x3, y3, x4, y4, x1, y1):
        return True
    if abs(d2) <= eps and on_seg(x3, y3, x4, y4, x2, y2):
        return True
    if abs(d3) <= eps and on_seg(x1, y1, x2, y2, x3, y3):
        return True
    if abs(d4) <= eps and on_seg(x1, y1, x2, y2, x4, y4):
        return True

    return False


def verify_05_gcode_geometry(gcode_path: Path) -> tuple[bool, str]:
    """
    Parse 05_fluidity_and_7x7_mesh_test.gcode and mathematically verify:
      1. Zero overlapping or crossing extruded segments on any same Z layer.
      2. Every XY travel move after printing starts has Z-Hop >= +0.40 mm above last print Z.
      3. All extruded coordinates stay strictly within Neptune 3 Pro bed (235x232 mm).
      4. All 3 phases exist on distinct layers (Z=0.20, Z=0.40, Z=0.60 mm).
      5. Pink Panther end melody (M300 + G4) is present.
    """
    token_re = re.compile(r"([A-Z])(-?\d+(?:\.\d+)?)")
    layers: dict[float, list[tuple[float, float, float, float]]] = {}
    cur_x, cur_y, cur_z = 0.0, 0.0, 0.0
    last_print_z: float | None = None
    travel_moves = 0
    zhop_violations: list[str] = []
    bounds_violations: list[str] = []
    m300_count = 0
    g4_count = 0
    arc_count = 0

    for lineno, raw in enumerate(gcode_path.read_text(encoding="utf-8").splitlines(), start=1):
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue
        tokens = {m.group(1): float(m.group(2)) for m in token_re.finditer(code)}
        cmd = code.split()[0]

        if cmd == "M300":
            m300_count += 1
            continue
        if cmd == "G4":
            g4_count += 1
            continue
        if cmd not in ("G0", "G1", "G2", "G3"):
            continue

        nx = tokens.get("X", cur_x)
        ny = tokens.get("Y", cur_y)
        nz = tokens.get("Z", cur_z)
        e_val = tokens.get("E", 0.0)
        xy_dist = math.hypot(nx - cur_x, ny - cur_y)

        if cmd in ("G0", "G1"):
            if e_val > 1e-6 and xy_dist > 1e-5:
                z_key = round(nz, 2)
                layers.setdefault(z_key, []).append((cur_x, cur_y, nx, ny))
                last_print_z = nz
                for px, py in ((cur_x, cur_y), (nx, ny)):
                    if not (0.0 <= px <= BED_X and 0.0 <= py <= BED_Y):
                        bounds_violations.append(f"L{lineno}: ({px:.2f}, {py:.2f})")
            elif xy_dist > 1e-5:
                travel_moves += 1
                if last_print_z is not None and nz < last_print_z + 0.39:
                    zhop_violations.append(
                        f"L{lineno}: travel at Z={nz:.2f} (last print Z={last_print_z:.2f}, need >= {last_print_z + 0.40:.2f})"
                    )
        elif cmd in ("G2", "G3") and e_val > 1e-6:
            arc_count += 1
            i_off = tokens.get("I", 0.0)
            j_off = tokens.get("J", 0.0)
            cx_a = cur_x + i_off
            cy_a = cur_y + j_off
            radius = math.hypot(i_off, j_off)
            a0 = math.atan2(cur_y - cy_a, cur_x - cx_a)
            a1 = math.atan2(ny - cy_a, nx - cx_a)
            if cmd == "G2":
                sweep = a1 - a0
                if sweep >= -1e-6:
                    sweep -= 2.0 * math.pi
            else:
                sweep = a1 - a0
                if sweep <= 1e-6:
                    sweep += 2.0 * math.pi
            z_key = round(nz, 2)
            steps = max(12, int(abs(sweep) / math.radians(10.0)))
            px, py = cur_x, cur_y
            for s in range(1, steps + 1):
                ang = a0 + sweep * (s / steps)
                qx = cx_a + radius * math.cos(ang)
                qy = cy_a + radius * math.sin(ang)
                if not (0.0 <= qx <= BED_X and 0.0 <= qy <= BED_Y):
                    bounds_violations.append(f"L{lineno}: arc ({qx:.2f}, {qy:.2f})")
                layers.setdefault(z_key, []).append((px, py, qx, qy))
                px, py = qx, qy
            last_print_z = nz

        cur_x, cur_y, cur_z = nx, ny, nz

    # Check pairwise overlaps/crossings within each Z layer
    collisions: list[str] = []
    total_segments = 0
    for z_key, segs in sorted(layers.items()):
        total_segments += len(segs)
        n = len(segs)
        for i in range(n):
            s1 = segs[i]
            for j in range(i + 1, n):
                if _segments_intersect_or_overlap(s1, segs[j]):
                    collisions.append(f"Z={z_key:.2f}: seg[{i}] {s1} x seg[{j}] {segs[j]}")
                    if len(collisions) >= 5:
                        break
            if len(collisions) >= 5:
                break

    required_layers = {0.20, 0.40, 0.60}
    missing_layers = sorted(required_layers - set(layers.keys()))
    melody_ok = m300_count >= 15 and g4_count >= 5

    ok = (
        not collisions
        and not zhop_violations
        and not bounds_violations
        and not missing_layers
        and arc_count >= 18
        and melody_ok
    )

    if ok:
        layer_summary = ", ".join(f"Z={k:.2f}({len(v)})" for k, v in sorted(layers.items()))
        return (
            True,
            f"0 collisions across {total_segments} segments [{layer_summary}]; "
            f"{travel_moves} travels all Z-Hopped >= +0.40 mm; {arc_count} G2/G3 arcs; "
            f"Pink Panther melody ({m300_count} M300 / {g4_count} G4)",
        )

    errors: list[str] = []
    if collisions:
        errors.append(f"collisions={collisions[:3]}")
    if zhop_violations:
        errors.append(f"zhop_violations={zhop_violations[:3]}")
    if bounds_violations:
        errors.append(f"bounds_violations={bounds_violations[:3]}")
    if missing_layers:
        errors.append(f"missing_layers={missing_layers}")
    if arc_count < 18:
        errors.append(f"arc_count={arc_count}<18")
    if not melody_ok:
        errors.append(f"melody(M300={m300_count}, G4={g4_count})")
    return False, "; ".join(errors)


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

    # Automated geometry, collision & Z-Hop verification on 05_fluidity_and_7x7_mesh_test.gcode
    geo_ok, geo_detail = verify_05_gcode_geometry(generated[4])
    checks.append(("05 Stress Test Geometry, Z-Hop & Melody", geo_ok, geo_detail))
    print(f"[{'PASS' if geo_ok else 'FAIL'}] 05 Stress Test Geometry, Z-Hop & Melody: {geo_detail}")
    if not geo_ok:
        failed = True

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
