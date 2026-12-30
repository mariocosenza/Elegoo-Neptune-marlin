# Elegoo Neptune 3 Pro — High-Efficiency Marlin 2.1.x Stable Fork

Dedicated, high-efficiency Marlin 2.1.x firmware for the **Elegoo Neptune 3 Pro** (`ZNP Robin Nano DW` / `STM32F401RC` @ 84 MHz, 224 KiB usable Flash post-bootloader, 64 KiB SRAM, 4 KB external I2C EEPROM), forked from `vehystrix/Elegoo-Neptune-marlin` (`Neptune3P`).

### Architecture & Active Physical Models
- **Sole Default `NEPTUNE_3_PRO` Profile & English-Only UI (`LCD_LANGUAGE en`):**
  - `235 × 232 mm` bed, `380` default E-steps, builds cleanly with `pio run -e MKS_E3_V2` without external `-D` flags.
  - Secondary UI languages removed (`LCD_LANGUAGE_2..5` disabled, `SelectLanguageKey` locked to English) and non-essential serial capability dumps disabled (`EXTENDED_CAPABILITIES_REPORT`, `M115_GEOMETRY_REPORT`, `AUTO_REPORT_SD_STATUS`) to maintain **>7% free Flash headroom**, while keeping **`M503`** enabled for EEPROM backup/verification.
- **Advanced Motion & Extrusion Physics (Slicer-Managed Retraction — `FWRETRACT` Disabled):**
  - **Factory-Calibrated `FT_MOTION` (`POLY5`) & Input Shaping:** ships pre-calibrated specifically for this Neptune 3 Pro with **`X = 48.0 Hz` (`zeta = 0.10`)** for the light printhead and **`Y = 39.0 Hz` (`zeta = 0.13`)** for the moving heated bed (`FTM_SHAPING_DEFAULT_FREQ_X/Y` and `SHAPING_FREQ_X/Y` baked into firmware defaults — zero manual entry needed after `M502`).
  - **`SMOOTH_LIN_ADVANCE` + `LIN_ADVANCE` (`ADVANCE_K = 0.075`, `ADVANCE_TAU = 0.02`, `1000 Hz`):** calibrated Direct Drive K-factor (`0.075`) baked in as default, paired with a software low-pass pressure filter eliminating extrusion acceleration spikes on the Direct Drive gears in synergy with **`FT_MOTION` (`POLY5`)**.
  - **Crisp Corners, StealthChop Anti-Shift Protection & Kinematic Caps:** `JUNCTION_DEVIATION_MM 0.020` for sharp 90° corners, `DEFAULT_MAX_ACCELERATION { 2000, 1200, 100, 1000 }` (`X ≤ 2000`, `Y ≤ 1200`, `Z = 100`, `E ≤ 1000 mm/s²`) + `DEFAULT_TRAVEL_ACCELERATION 1200`, `DEFAULT_MAX_FEEDRATE { 250, 250, 10, 45 }`, `HOMING_FEEDRATE_MM_M Z = 4 mm/s` (dual-Z parallel safe), explicit TMC2209 Standalone timing (`MINIMUM_STEPPER_PRE/POST_DIR_DELAY 400 ns`, `MINIMUM_STEPPER_PULSE_NS 1000 ns`), **`FTM_DIR_CHANGE_HOLD_X/Y`** enabled for rapid direction reversals, `INPUT_SHAPING_E_SYNC` & `ADAPTIVE_STEP_SMOOTHING` disabled (redundant with `FT_MOTION` `1000 Hz`, freeing Flash & ISR cycles), plus `EDGE_STEPPING`.
  - **`ARC_SUPPORT` (`G2`/`G3`, calibrated for 0.4 mm nozzle):** `MIN_ARC_SEGMENT_MM 0.2`, `MAX_ARC_SEGMENT_MM 0.5` (`< 8 µm` chord error on 4–5 mm holes), `MIN_CIRCLE_SEGMENTS 72` (maximum roundness on small holes), `N_ARC_CORRECTION 15`, `SLOWDOWN` (`SLOWDOWN_DIVISOR 2`), `JD_HANDLE_SMALL_SEGMENTS` + `MIN_STEPS_PER_SEGMENT 6` (eliminates micro-blobs on tight first-layer corners), `NO_WORKSPACE_OFFSETS`, and enlarged buffers (`BLOCK_BUFFER_SIZE 32`, `BUFSIZE 16`, `RX_BUFFER_SIZE 256`, `TX_BUFFER_SIZE 64`).
  - **Clean Hardware Fan PWM (`FAST_PWM_FAN`, `FAN_SOFT_PWM` disabled):** `PA7` (`TIM3_CH2` @ `1000 Hz`, full 8-bit 256-level linearity, separate from `STEP_TIMER TIM9` and `TEMP_TIMER TIM10`) with zero software-PWM conflict or mid-speed fan buzzing.
- **Thermal Control & Stock PTFE Heatbreak Protection:**
  - **`MPCTEMP` (Model Predictive Control)** on the hotend (`MPC_HEATER_POWER { 40.0f }`, `MPC_INCLUDE_FAN`, `MPC_AUTOTUNE`, `MPC_EDIT_MENU`) + **`PIDTEMPBED`** on the heated bed.
  - **`HEATER_0_MAXTEMP 260 °C`** (protects the stock internal PTFE liner from thermal degradation) + **`EXTRUDER_AUTO_FAN_TEMPERATURE 40 °C`** to prevent PTFE heat creep.
- **High-Precision 7×7 ABL (49 Points), X-Axis Twist Compensation (`M423`) & Zero SD Stutter:**
  - **`GRID_MAX_POINTS_X/Y = 7`** (49 real bilinear mesh points) with **`MULTIPLE_PROBING = 3`** (`Z_CLEARANCE_BETWEEN_PROBES 3.0 mm`, `Z_CLEARANCE_MULTI_PROBE 1.5 mm`), **`PROBING_HEATERS_OFF`** (`WAIT_FOR_BED_HEATER` off — eliminates bed PWM EMI on the inductive probe with zero probing delay), hardware-matched margins (`LEFT 20`, `RIGHT 29`, `FRONT 24`, `BACK 20` → probe grid `X[20..206] Y[24..212]`, nozzle `X[48.5..234.5] Y[2..190]`, `EXTRAPOLATE_BEYOND_GRID`), and **`X_AXIS_TWIST_COMPENSATION`** (`XATC_MAX_POINTS 3`, `M423`).
  - Safe 7×7 → 6×6 downsampling (`[0, 1, 2, 4, 5, 6]`) strictly bounded to the 36 VP/TJC slots (`0..35`) of the stock touchscreen (**no screen firmware flash required**), plus automatic verified EEPROM persistence (`settings.save()`) with serial + TJC error feedback.
  - **`POWER_LOSS_RECOVERY` disabled** + **`SD_SPI_SPEED SPI_FULL_SPEED`** + **`SD_CHECK_AND_RETRY`** + **`FILAMENT_RUNOUT_DISTANCE_MM 7`** (eliminates false vibration triggers) + planner-priority DWIN telemetry deferral (`115200` bps).
- **Real Slicer Progress (`M73`), Cold-Extrusion Safety & Host Integration:** `SET_PROGRESS_MANUALLY` + `SET_PROGRESS_PERCENT` + `SET_REMAINING_TIME` + `SHOW_REMAINING_TIME` wired directly to the stock DWIN display, **`PAUSE_PARK_NOZZLE_TIMEOUT 300 s`** (5 min) + **`PAUSE_REHEAT_FAST_RESUME`** + DWIN Load/Unload cold-extrusion guard (`≥ 185 °C` with automatic reheat & warning prompt), `BABYSTEPPING` + `BABYSTEP_ZPROBE_OFFSET` + `BABYSTEP_ALWAYS_AVAILABLE` (live sync with `M851 Z`), `PARK_HEAD_ON_PAUSE` (`X10 Y10 Z+15 mm`, Direct Drive `70 mm` unload/load), `HOST_ACTION_COMMANDS` + `HOST_PROMPT_SUPPORT`.
- **Verified Memory Footprint (`MKS_E3_V2` / `STM32F401RC`):**
  - **Flash (ELF):** **`93.3%`** (`214,076 / 229,376` bytes; `.bin` `214,580` bytes = **`93.55%`**, `14,796` bytes free — limit `≤ 96%`)
  - **RAM:** **`40.5%`** (`26,568 / 65,536` bytes — limit `≤ 85%`)

---

## 1. Download & Flash via microSD

1. **Download the `Neptune-3-Pro-Firmware` bundle:**
   - Open **Actions → Build Elegoo Neptune 3 Pro Firmware**, select the latest successful run, and download the **`Neptune-3-Pro-Firmware`** ZIP artifact containing `ZNP_ROBIN_NANO.bin` and the 5 calibration `.gcode` files.
   - To compile locally: `pio run -e MKS_E3_V2` (output at `.pio/build/MKS_E3_V2/ZNP_ROBIN_NANO.bin`).
2. **Prepare the microSD card:**
   - Format a microSD card (≤ 32 GB) as **FAT32** (`4096`-byte allocation unit).
   - Copy `ZNP_ROBIN_NANO.bin` and the five `.gcode` calibration files to the **root directory** of the microSD card.
   - **microSD Filename & Root Hygiene (DWIN Parser Note):** Use **only letters, numbers, `-` and `_`** in `.gcode` filenames — avoid special characters, spaces, or symbols such as `+` (for example, OrcaSlicer profile names containing `PLA+`). Keep only a small number of files in the root directory of the microSD card so the stock DWIN file-list parser never fails to start a print.
3. **Flash the printer:**
   - Power off the printer, insert the microSD card into the mainboard slot, power on, and wait ~15–30 s for completion.
   - **Delete `ZNP_ROBIN_NANO.bin`** from the microSD card afterward to prevent accidental reflashing.

---

## 2. 5-Step Calibration & Verification Guide (Included `.gcode` Bundle)

Run the 5 `.gcode` files extracted from **`Neptune-3-Pro-Firmware`** in order after flashing:

1. **`01_reset_eeprom.gcode` — EEPROM Initialization & Calibrated FTMotion / LA Activation:**
   - Runs `M502` (loads factory defaults with calibrated `X = 48.0 Hz / 0.10`, `Y = 39.0 Hz / 0.13`, `K = 0.075`), enables **`FT_MOTION` (`POLY5`)** with `M493 S1`, explicitly confirms the calibrated ZV shaper parameters (`M493 X C1 A48.0 I0.10`, `M493 Y C1 A39.0 I0.13`) and Direct Drive Linear Advance (`M900 K0.075`), saves to EEPROM (`M500`), and prints full serial verification (`M503`).
2. **`02_thermal_autotune_mpc_pid.gcode` — PID Bed (60 °C) & MPC Hotend (210 °C) Autotune:**
   - First runs **`M303 E-1 S60 C8 U1`** (60 °C bed PID calibration) and immediately saves (`M500`), then runs `M106 S255` + **`M306 E0 S210 T`** (non-interactive MPC hotend calibration targeting 210 °C with bounded ambient stabilization timeout), turns off the fan (`M107`), saves (`M500`), cools down, and beeps (`M300 S1200 P250`).
3. **Mandatory Hot-Bed 7×7 ABL (60 °C / 140 °C) & Z-Offset Save (Touchscreen):**
   - Preheat the bed to **60 °C** (wait 5–10 min for thermal soak; nozzle is held at **140 °C** by `PREHEAT_BEFORE_LEVELING`), clean the nozzle tip, and start **Level** (`G29`).
   - All **49 points (7×7, 3 probes per point)** are probed and automatically saved & verified to EEPROM; then tune Z-Offset with paper (`Z = 0.1 mm`) and tap **Back / Save**.
4. **`03_esteps_100mm_calibration.gcode` — Direct Drive E-Steps (100 mm):**
   - Mark your filament **120 mm** above the extruder intake before running. The file heats to 210 °C and extrudes 100 mm slowly (`1 mm/s`) for zero slip. Measure the remaining length `R` to the mark, compute `new_E = current_E * 100 / (120 - R)`, and save via `M92 E<new_E>` + `M500`.
5. **`04_linear_advance_k_pattern.gcode` & `05_fluidity_and_7x7_mesh_test.gcode` — K-Factor & Collision-Free 3-Layer Fluidity Test:**
   - Print **`04_linear_advance_k_pattern.gcode`** (`K = 0.00` to `0.12`, step `0.02`, 20 → 80 → 20 mm/s transitions), pick the most uniform line, and save with `M900 K<best>` + `M500`.
   - Print **`05_fluidity_and_7x7_mesh_test.gcode`** (PLA 210 °C / 60 °C, zero same-layer crossings, `+0.40 mm` Z-Hop on every travel move, verified automatically in CI):
     - **Phase A — Layer 1 (`Z = 0.20 mm`):** Outer perimeter (`215 × 212 mm`) + **9 disjoint calibration patches** (4 corners, 4 mid-edges, `100 × 100 mm` center base pad) to validate the 7×7 ABL mesh across the entire bed.
     - **Phase B — Layer 2 (`Z = 0.40 mm`):** High-speed concentric **`G2`/`G3` arcs** (`60 → 120 → 180 mm/s`, 4 mm radial spacing) printed cleanly on top of the center pad.
     - **Phase C — Layer 3 (`Z = 0.60 mm`):** Fast **Gyroid infill** (`80 × 80 mm` @ `150 mm/s`) above the arcs to stress **`FT_MOTION` (`POLY5`, `X48 Y39`)** + **`SMOOTH_LIN_ADVANCE` (`K=0.075`)**, finishing with safe park and the ***We Will Rock You* ×2 rhythm** (`M300` + `G4`, optimized for the monotonic DWIN buzzer).

---

## 3. Recommended OrcaSlicer Settings (Stock PTFE-Lined Heatbreak)

| OrcaSlicer Parameter | Recommended Value | Notes |
| :--- | :--- | :--- |
| **G-code flavor** | **`Marlin 2`** | Native Marlin 2.1.x dialect |
| **Printable area** | **`235 × 232 mm`** (Max Z `280 mm`) | Matches Neptune 3 Pro `X_BED_SIZE` / `Y_BED_SIZE` limits |
| **Max acceleration X / Y & Travel** | **`Maximum acceleration X = 2000 mm/s²`**, **`Y = 1200 mm/s²`**, **`Travel = 150–180 mm/s`** | Prevents StealthChop layer shifts on the TMC2209 Standalone drivers during fast `G2`/`G3` arcs and Gyroid infill |
| **Max volumetric speed** | **`12 mm³/s` (PLA) / `9 mm³/s` (PETG)** | Safe melt-zone ceiling for the stock PTFE-lined heatbreak + 0.4 mm nozzle |
| **Outer wall / Infill speed** | **`60–75 mm/s` outer wall / `120–140 mm/s` infill** | Maximizes surface gloss & dimensional accuracy without outrunning hotend melt capacity |
| **Retraction** | **Slicer-managed** (`0.8–1.0 mm`, `35–45 mm/s`) | `FWRETRACT` intentionally disabled; keep retraction in OrcaSlicer |
| **Z-Hop when retracting** | **`0.4 mm`** | Prevents nozzle collisions with infill/prints during travel moves |
| **Arc fitting (`G2`/`G3`)** | **Enabled (`ARC_SUPPORT` ON)** | Calibrated for 0.4 mm nozzle (`0.2–0.5 mm`, `MIN_CIRCLE_SEGMENTS 72`, `N_ARC_CORRECTION 15`, `BLOCK_BUFFER_SIZE 32`, `NO_WORKSPACE_OFFSETS`, PLR off) |
| **Supports remaining times** | **Enabled (`M73 P... R...`)** | Enable in **Printer Settings → General → Supports remaining times** so OrcaSlicer updates real progress % and remaining time on the DWIN screen |
| **Start G-code (ABL Mesh)** | `G28` followed by **`M420 S1`** | Explicitly activates the saved 7×7 (49-point) EEPROM mesh at print start |

### Recommended Anti-Ooze Start G-Code (OrcaSlicer)
Pre-warms the nozzle to `140 °C` while the bed heats (zero ooze during homing), enables the saved 7×7 mesh (`M420 S1`), purges cleanly along the left edge, and performs a micro-retraction + fast wipe before moving to the print:

```gcode
G90 ; Absolute positioning
M83 ; Relative extrusion
M140 S[bed_temperature_initial_layer_single] ; Start heating bed
M104 S140 ; Standby nozzle temp (no ooze during homing)
M190 S[bed_temperature_initial_layer_single] ; Wait for bed temp
G28 ; Home all axes
M420 S1 ; Activate saved 7x7 ABL mesh
G1 X2.5 Y20.0 Z5.0 F6000 ; Park over left purge zone while heating
M109 S[nozzle_temperature_initial_layer] ; Wait for print temp
G92 E0
G1 Z0.28 F1200
G1 X2.5 Y180.0 E11.5 F1500 ; Purge line 1
G1 X3.1 Y180.0 E0.1 F1500
G1 X3.1 Y25.0 E11.0 F1500 ; Purge line 2
G1 E-0.6 F2400 ; Anti-ooze micro-retraction
G1 X6.0 Y20.0 Z0.28 F9000 ; Fast wipe snap-off
G1 Z0.60 F1800 ; Z-Hop before moving to first layer
G92 E0
```

### Recommended End G-Code (OrcaSlicer — Monotonic DWIN Buzzer)
Parks safely, powers off heaters/fans/steppers, and plays the percussive ***We Will Rock You* ×2** completion rhythm tuned for the fixed-frequency DWIN piezoelectric buzzer:

```gcode
G91 ; Relative positioning
G1 E-2.0 F2400 ; Retract filament
G1 Z10.0 F1800 ; Raise Z safely
G90 ; Absolute positioning
G0 X10.0 Y220.0 F6000 ; Present print bed
M106 S0 ; Cooling fan off
M104 S0 ; Hotend off
M140 S0 ; Bed off
M84 ; Disable steppers
M400
; Completion rhythm (We Will Rock You x2 - optimized for monotonic DWIN buzzer)
M300 S1000 P120
G4 P120
M300 S1000 P120
G4 P120
M300 S1000 P300
G4 P400
M300 S1000 P120
G4 P120
M300 S1000 P120
G4 P120
M300 S1000 P300
```

### Optional: X-Axis Twist Compensation (`M423`, 3 Points)
Because the inductive probe sits offset from the nozzle (`X -28.5 mm`, `Y +22.0 mm`), any slight mechanical twist in the X extrusion causes a systematic left-to-right first-layer squish difference even after `G29`. You can fine-tune it via serial/USB with **`M423`** (saved in EEPROM):

```gcode
M423                 ; Report current X-twist offsets (indices X0=left, X1=center, X2=right)
M423 X0 Z-0.03       ; Example: lower nozzle by 0.03 mm on the left side
M423 X2 Z0.02        ; Example: raise nozzle by 0.02 mm on the right side
M500                 ; Save to EEPROM
G29                  ; Re-run 7x7 ABL (X-twist offsets are applied to future meshes)
```
To reset X-twist offsets back to zero: `M423 R` followed by `M500`.

---

<p align="center"><img src="buildroot/share/pixmaps/logo/marlin-outrun-nf-500.png" height="250" alt="MarlinFirmware's logo" /></p>

<h1 align="center">Marlin 3D Printer Firmware</h1>

<p align="center">
    <a href="/LICENSE"><img alt="GPL-V3.0 License" src="https://img.shields.io/github/license/marlinfirmware/marlin.svg"></a>
    <a href="//github.com/MarlinFirmware/Marlin/graphs/contributors"><img alt="Contributors" src="https://img.shields.io/github/contributors/marlinfirmware/marlin.svg"></a>
    <a href="//github.com/MarlinFirmware/Marlin/releases"><img alt="Last Release Date" src="https://img.shields.io/github/release-date/MarlinFirmware/Marlin"></a>
    <a href="//github.com/MarlinFirmware/Marlin/actions/workflows/ci-build-tests.yml"><img alt="CI Status" src="https://github.com/MarlinFirmware/Marlin/actions/workflows/ci-build-tests.yml/badge.svg"></a>
    <a href="//github.com/sponsors/thinkyhead"><img alt="GitHub Sponsors" src="https://img.shields.io/github/sponsors/thinkyhead?color=db61a2"></a>
    <br />
    <a href="//bsky.app/profile/marlinfw.org"><img alt="Follow marlinfw.org on Bluesky" src="https://img.shields.io/badge/Follow%20@marlinfw.org-0085ff?logo=bluesky&logoColor=white"></a>
    <a href="//fosstodon.org/@marlinfirmware"><img alt="Follow MarlinFirmware on Mastodon" src="https://img.shields.io/mastodon/follow/109450200866020466?domain=https%3A%2F%2Ffosstodon.org&logoColor=%2300B&style=social"></a>
</p>

### 🌍 Translations

<table>
<tr>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=an">Aragonés</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=bg">Български</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=ca">Català</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=cs">Čeština</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=da">Dansk</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=de">Deutsch</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=el">Ελληνικά</a></td>
</tr>
<tr>
  <td><a href="//github.com/MarlinFirmware/Marlin">English</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=es">Español</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=eu">Euskara</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=fi">Suomi</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=fr">Français</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=gl">Galego</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=hr">Hrvatski</a></td>
</tr>
<tr>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=hu">Magyar</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=it">Italiano</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=ja">にほんご</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=ko">한국어</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=nl">Nederlands</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=pl">Polski</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=pt">Português</a></td>
</tr>
<tr>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=pt-BR">Português (Brasil)</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=ro">Română</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=ru">Русский</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=sk">Slovenčina</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=sv">Svenska</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=tr">Türkçe</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=uk">Українська</a></td>
</tr>
<tr>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=vi">Tiếng Việt</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=zh-CN">简体中文</a></td>
  <td><a href="//translate.google.com/translate?u=github.com/MarlinFirmware/Marlin&sl=auto&tl=zh-TW">繁體中文</a></td>
  <td></td>
  <td></td>
  <td></td>
  <td></td>
</tr>
</table>

Official documentation can be found at the [Marlin Home Page](//marlinfw.org/).

Please test this firmware and let us know if it misbehaves in any way. Volunteers are standing by!

---

## Marlin 2.1 Bugfix Branch

**Not for production use. Use with caution!**

Marlin 2.1 supports both 32-bit ARM and 8-bit AVR boards while adding support for up to 9 coordinated axes and to up to 8 extruders.

This branch is for patches to the latest 2.1.x release version. Periodically this branch will form the basis for the next minor 2.1.x release.

Download earlier versions of Marlin on the [Releases page](//github.com/MarlinFirmware/Marlin/releases).

## Example Configurations

Before you can build Marlin for your machine you'll need a configuration for your specific hardware. Upon request, your vendor will be happy to provide you with the complete source code and configurations for your machine, but you'll need to get updated configuration files if you want to install a newer version of Marlin. Fortunately, Marlin users have contributed hundreds of tested configurations to get you started. Visit the [MarlinFirmware/Configurations](//github.com/MarlinFirmware/Configurations) repository to find the right configuration for your hardware. Make sure to select a compatible branch! [The Marlin Download Page](//marlinfw.org/meta/download/) matches compatible software and configuration packages.

## Building Marlin 2.1

To build and upload Marlin you will use one of these tools:

- The free [Visual Studio Code](//code.visualstudio.com/download) using the [Auto Build Marlin](//marlinfw.org/docs/basics/auto_build_marlin.html) extension.
- Marlin is optimized to build with the [PlatformIO IDE](//platformio.org/) extension for Visual Studio Code.
- You can also use VSCode with devcontainer : See [Installing Marlin (VSCode devcontainer)](https://marlinfw.org/docs/basics/install_devcontainer_vscode.html).
- You can still build Marlin with [Arduino IDE](//www.arduino.cc/en/main/software) : See [Building Marlin with Arduino](//marlinfw.org/docs/basics/install_arduino.html). We hope to improve the Arduino build experience, but at this time, PlatformIO is the preferred choice.

## 32-bit ARM boards

Marlin is compatible with a plethora of 32-bit ARM boards, which offer ample computational power and memory and allows Marlin to deliver state-of-the-art performance and features we like to see in modern 3d printers. Some of the newer features in Marlin will require use of a 32-bit ARM board.

## 8-Bit AVR Boards

Marlin originates from the era of Arduino based 8-bit boards, and we aim to support 8-bit AVR boards in perpetuity. Both 32-bit and 8-bit boards are covered by a single code base that can apply to all machines. Our goal is to support casual hobbyists, tinkerers, and owners of older machines and boards, striving to allow them to benefit from the community's innovations just as much as those with fancier machines and newer boards. In addition, these venerable AVR-based machines are often the best for testing and feedback!

## Hardware Abstraction Layer (HAL)

Marlin's Hardware Abstraction Layer provides a common API for all the platforms it targets. This allows Marlin code to address the details of motion and user interface tasks at the lowest and highest levels with no system overhead, tying all events directly to the hardware clock.

Every new HAL opens up a world of hardware. Marlin currently has HALs for more than a dozen platforms. While AVR and STM32 are the most well known and popular ones, others like ESP32 and LPC1768 support a variety of less common boards. At this time, an HAL for RP2040 is available in beta; we would like to add one for the Duet3D family of boards. A HAL that wraps an RTOS is an interesting concept that could be explored.

Did you know that Marlin includes a Simulator that can run on Windows, macOS, and Linux? Join the Discord to help move these sub-projects forward!

### Supported Platforms

| Platform | MCU | Example Boards |
| --- | --- | --- |
| [Arduino AVR](//www.arduino.cc/) | ATmega | RAMPS, Melzi, RAMBo |
| [Teensy++ 2.0](//www.microchip.com/en-us/product/AT90USB1286) | AT90USB1286 | Printrboard |
| [Arduino Due](//www.arduino.cc/en/Guide/ArduinoDue) | SAM3X8E | RAMPS-FD, RADDS, RAMPS4DUE |
| [ESP32](//github.com/espressif/arduino-esp32) | ESP32 | FYSETC E4, E4d@BOX, MRR |
| [GD32](//www.gigadevice.com/) | GD32 ARM Cortex-M4 | Creality MFL GD32 V4.2.2 |
| [HC32](//www.huazhoucn.com/) | HC32 | Ender-2 Pro, Voxelab Aquila |
| [LPC1768](//www.nxp.com/products/processors-and-microcontrollers/arm-microcontrollers/general-purpose-mcus/lpc1700-cortex-m3/512-kb-flash-64-kb-sram-ethernet-usb-lqfp100-package:LPC1768FBD100) | ARM® Cortex-M3 | MKS SBASE, Re-ARM, Selena Compact |
| [LPC1769](//www.nxp.com/products/processors-and-microcontrollers/arm-microcontrollers/general-purpose-mcus/lpc1700-cortex-m3/512-kb-flash-64-kb-sram-ethernet-usb-lqfp100-package:LPC1769FBD100) | ARM® Cortex-M3 | Smoothieboard, Azteeg X5 mini, TH3D EZBoard |
| [Pico RP2040](//www.raspberrypi.com/documentation/microcontrollers/pico-series.html) | Dual Cortex M0+ | BigTreeTech SKR Pico |
| [STM32F103](//www.st.com/en/microcontrollers-microprocessors/stm32f103.html) | ARM® Cortex-M3 | Malyan M200, GTM32 Pro, MKS Robin, BTT SKR Mini |
| [STM32F401](//www.st.com/en/microcontrollers-microprocessors/stm32f401.html) | ARM® Cortex-M4 | ARMED, Rumba32, SKR Pro, Lerdge, FYSETC S6, Artillery Ruby |
| [STM32F7x6](//www.st.com/en/microcontrollers-microprocessors/stm32f7x6.html) | ARM® Cortex-M7 | The Borg, RemRam V1 |
| [STM32G0B1RET6](//www.st.com/en/microcontrollers-microprocessors/stm32g0x1.html) | ARM® Cortex-M0+ | BigTreeTech SKR mini E3 V3.0 |
| [STM32H743xIT6](//www.st.com/en/microcontrollers-microprocessors/stm32h743-753.html) | ARM® Cortex-M7 | BigTreeTech SKR V3.0, SKR EZ V3.0, SKR SE BX V2.0/V3.0 |
| [SAMD21P20A](//www.adafruit.com/product/4064) | ARM® Cortex-M0+ | Adafruit Grand Central M4 |
| [SAMD51P20A](//www.adafruit.com/product/4064) | ARM® Cortex-M4 | Adafruit Grand Central M4 |
| [Teensy 3.2/3.1](//www.pjrc.com/teensy/teensy31.html) | MK20DX256VLH7 ARM® Cortex-M4 |
| [Teensy 3.5](//www.pjrc.com/store/teensy35.html) | MK64FX512-VMD12 ARM® Cortex-M4 |
| [Teensy 3.6](//www.pjrc.com/store/teensy36.html) | MK66FX1MB-VMD18 ARM® Cortex-M4 |
| [Teensy 4.0](//www.pjrc.com/store/teensy40.html) | MIMXRT1062-DVL6B ARM® Cortex-M7 |
| [Teensy 4.1](//www.pjrc.com/store/teensy41.html) | MIMXRT1062-DVJ6B ARM® Cortex-M7 |
| Linux Native | x86 / ARM / RISC-V | Raspberry Pi GPIO |
| Simulator | Windows, macOS, Linux | Desktop OS |
| [All supported boards](//marlinfw.org/docs/hardware/boards.html#boards-list) | All platforms | All boards |

## Marlin Discord

The [Marlin Firmware Discord](//discord.gg/marlin-firmware-461605380783472640) is a great place to discuss issues with Marlin users and developers, get interactive help with troubleshooting, and build on your best ideas to improve to Marlin in tandem with the most active members of the development team.

<p align="center">
  <a target="_blank" href="https://discord.gg/marlin-firmware-461605380783472640">
    <img src="https://dcbadge.limes.pink/api/server/https://discord.gg/marlin-firmware-461605380783472640">
  </a>
</p>

## Other Marlin Support

The Issue Queue is reserved for Bug Reports and Feature Requests. Please use the following resources for help with configuration and troubleshooting:

- [Marlin Documentation](//marlinfw.org) - Official Marlin documentation
- ["Marlin Firmware"](//www.facebook.com/groups/1049718498464482/) Facebook Group
- [Marlin Forum](//forums.reprap.org/list.php?415) at RepRap.org
- ["Marlin Firmware for 3D Printers"](//www.facebook.com/groups/3Dtechtalk/) Facebook Group
- [Marlin Configuration](//www.youtube.com/results?search_query=marlin+configuration) playlist on YouTube

## Contributing Patches

Contribute your patches to Marlin by submitting a Pull Request to the ([bugfix-2.1.x](//github.com/MarlinFirmware/Marlin/tree/bugfix-2.1.x)) branch.

- We use the `bugfix-2.1.x` branch to fix bugs and integrate new features into the latest firmware. Use with caution!
- We maintain `lts-x.x.x` branches, mainly for vendors, so that older versions of Marlin can be patched as-needed to stay functional and fix bugs.
- Follow the [Coding Standards](//marlinfw.org/docs/development/coding_standards.html) to gain points with the maintainers.
- Please submit Feature Requests and Bug Reports to the [Issue Queue](//github.com/MarlinFirmware/Marlin/issues/new/choose). See above for user support.
- Whenever you add new features, be sure to add one or more build tests to `buildroot/tests`. Any tests added to a PR will be run within that PR on GitHub servers as soon as they are pushed. To minimize iteration be sure to run your new tests locally, if possible.
  - Local build tests:
    - All: `make tests-config-all-local`
    - Single: `make tests-config-single-local TEST_TARGET=...`
  - Local build tests in Docker:
    - All: `make tests-config-all-local-docker`
    - Single: `make tests-config-all-local-docker TEST_TARGET=...`
  - To run all unit test suites:
    - Using PIO: `platformio run -t test-marlin`
    - Using Make: `make unit-test-all-local`
    - Using Docker + make: `make unit-test-all-local-docker`
  - To run a single unit test suite:
    - Using PIO: `platformio run -t marlin_<test-suite-name>`
    - Using make: `make unit-test-single-local TEST_TARGET=<test-suite-name>`
    - Using Docker + make: `make unit-test-single-local-docker TEST_TARGET=<test-suite-name>`
- If your feature can be unit tested, add one or more unit tests. For more information see our documentation on [Unit Tests](test).

## Contributors

Marlin is constantly improving thanks to a huge number of contributors from all over the world bringing their specialties and talents. Huge thanks are due to [all the contributors](//github.com/MarlinFirmware/Marlin/graphs/contributors) who regularly patch up bugs, help direct traffic, and basically keep Marlin from falling apart. Marlin's continued existence would not be possible without them.

Marlin Firmware original logo design by Ahmet Cem TURAN [@ahmetcemturan](//github.com/ahmetcemturan).

## Project Leadership

| Name | Role | Link | Donate |
| --- | --- | --- | --- |
| 🇺🇸 Scott Lahteine | Project Lead | [[@thinkyhead](//github.com/thinkyhead)] | [❤️ Donate](//marlinfw.org/docs/development/contributing.html#donate) |
| 🇳🇿 Peter Ellens | Admin | [[@ellensp](//github.com/ellensp)] | [❤️ Donate](//ko-fi.com/ellensp) |
| 🇬🇧 Chris Pepper | Admin | [[@p3p](//github.com/p3p)] |
| 🇺🇸 Keith Bennett | Admin | [[@thisiskeithb](//github.com/thisiskeithb)] | [❤️ Donate](//github.com/sponsors/thisiskeithb) |
| 🇺🇸 Roxanne Neufeld | Admin | [[@Roxy-3D](//github.com/Roxy-3D)] |
| 🇺🇸 Jason Smith | Admin | [[@sjasonsmith](//github.com/sjasonsmith)] |
| 🇧🇷 Victor Oliveira | Admin | [[@rhapsodyv](//github.com/rhapsodyv)] |
| 🇺🇸 Bob Kuhn | Admin | [[@Bob-the-Kuhn](//github.com/Bob-the-Kuhn)] |
| 🇳🇱 Erik van der Zalm | Founder | [[@ErikZalm](//github.com/ErikZalm)] |

## Star History

<a id="starchart" href="//star-history.com/#MarlinFirmware/Marlin&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=MarlinFirmware/Marlin&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=MarlinFirmware/Marlin&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=MarlinFirmware/Marlin&type=Date" />
  </picture>
</a>

## License

Marlin is published under the [GPL license](/LICENSE) because we believe in open development. The GPL comes with both rights and obligations. Whether you use Marlin firmware as the driver for your open or closed-source product, you must keep Marlin open, and you must provide your compatible Marlin source code to end users upon request. The most straightforward way to comply with the Marlin license is to make a fork of Marlin on GitHub, perform your modifications, and direct users to your modified fork.
