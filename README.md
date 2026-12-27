# Elegoo Neptune 3 Pro — Marlin 2.1.x Stable Fork

Dedicated, ready-to-flash Marlin 2.1.x firmware for the **Elegoo Neptune 3 Pro** (`ZNP Robin Nano DW` / `STM32F401RC` board, 224 KiB usable Flash post-bootloader + 4 KB external I2C EEPROM), forked from `vehystrix/Elegoo-Neptune-marlin` (`Neptune3P`).

### Key Features of This Build
- **Sole Default `NEPTUNE_3_PRO` Profile** (`Marlin/Configuration.h`): `235 × 232 mm` bed, `380` E-steps, builds directly with `pio run -e MKS_E3_V2` without any external `-D` flags.
- **Internal 7×7 (49-Point) ABL Mesh with Native Stock 6×6 Display Mapping (No Screen Flash Required):**
  - Marlin's bilinear bed leveling engine probes and applies all **49 real points (7×7)** for high-precision Z compensation across the entire PEI bed.
  - The display driver (`Marlin/src/lcd/extui/dgus/elegoo/DGUSDisplayDef.cpp` and `G29.cpp`) safely downsamples the 49 points onto the **36 slots (`0..35`)** of the stock TJC/DWIN touchscreen (representative indices `[0, 1, 2, 4, 5, 6]`), preventing any out-of-bounds VP or widget writes without needing to flash the screen firmware.
- **Automatic Verified EEPROM Save After ABL:** upon completing `G29` from the touchscreen (`RTS_AutoBedLevelPage()`), the firmware validates the mesh (`leveling_is_valid()`), refreshes the 36 display values, and automatically calls `settings.save()`, checking its boolean return value with serial feedback (`echo:EEPROM save OK` / `Error:EEPROM save FAILED`) and a TJC error popup (`err_sdwrite`) on failure. The same verification protects Z-Offset saves.
- **Zero CPU Stutters (`POWER_LOSS_RECOVERY` Disabled + Optimized DWIN Serial & Buffers):**
  - **`POWER_LOSS_RECOVERY` intentionally disabled** (`Marlin/Configuration_adv.h`): eliminates periodic microSD writes and SPI bus interrupts during fast moves, removing micro-pauses and perimeter blobs while freeing ~6 KB of Flash.
  - **DWIN Serial Optimization (`115200` bps):** periodic screen telemetry (`EachMomentUpdate()`) is briefly deferred whenever the motion planner buffer drops below 50% during dense print bursts, ensuring the display never starves `planner.buffer_line()`.
  - **Balanced Motion & Buffers:** `ARC_SUPPORT` (`G2`/`G3`, `0.5–1.0 mm`), `FT_MOTION` (`POLY5`), `LIN_ADVANCE`, `BLOCK_BUFFER_SIZE 32`, `BUFSIZE 16`, `TX_BUFFER_SIZE 32`, `RX_BUFFER_SIZE 128`, and `SD_CHECK_AND_RETRY`.
- **Safety, Usability & Host Compatibility:** `BABYSTEPPING` + `BABYSTEP_ZPROBE_OFFSET` + `BABYSTEP_ALWAYS_AVAILABLE` (live Z-Offset synced directly with `M851 Z`), `PARK_HEAD_ON_PAUSE` (`X10 Y10 Z+15 mm`), Direct Drive filament change lengths (`70 mm`), `PIDTEMPBED`, `HOST_ACTION_COMMANDS` + `HOST_PROMPT_SUPPORT` (OctoPrint / Octo4a / Mainsail / Pronterface), and consistent hot-bed ABL preheat (`60 °C` bed / `140 °C` nozzle).
- **Verified Memory Footprint (`MKS_E3_V2` / `STM32F401RC`):** **RAM `41.1%`** (26,940 / 65,536 bytes, limit `≤ 85%`) and **Flash `93.1%`** (213,560 / 229,376 bytes; `.bin` `214,064` bytes, over 15 KiB free, limit `≤ 97%`).
- **Automated CI/CD & Verification Suite** (`.github/workflows/build-neptune-3-pro.yml` + `tests/fluidity_stress_test.py`): compiles with PlatformIO, validates configuration and memory limits, and publishes the **`Neptune-3-Pro-Firmware`** artifact containing the binary plus 3 calibration & stress-test G-code files.

---

## 1. Download & Flash via microSD

1. **Download the `Neptune-3-Pro-Firmware` bundle:**
   - Open **Actions → Build Elegoo Neptune 3 Pro Firmware**, select the latest successful run, and download the **`Neptune-3-Pro-Firmware`** ZIP artifact.
   - The ZIP archive contains:
     - `ZNP_ROBIN_NANO.bin` (printer firmware)
     - `01_reset_eeprom.gcode`
     - `02_pid_autotune_60_210.gcode`
     - `03_fluidity_arc_infill_stress_test.gcode`
   - To compile locally: `pio run -e MKS_E3_V2` (binary output at `.pio/build/MKS_E3_V2/ZNP_ROBIN_NANO.bin`).
2. **Prepare the microSD card:**
   - Format a microSD card (≤ 32 GB) as **FAT32** with a **4096-byte** allocation unit size.
   - Copy `ZNP_ROBIN_NANO.bin` to the **root directory** of the microSD card (alongside the three utility `.gcode` files).
3. **Flash the firmware:**
   - Power off the printer, insert the microSD card into the mainboard slot, and power on.
   - Wait for the update to complete (~15–30 s), then **delete `ZNP_ROBIN_NANO.bin`** from the microSD card to prevent unintended reflashing on subsequent reboots.

> **Note (`EEPROM_INIT_NOW`):** On the first boot after flashing a new build, the EEPROM is re-initialized to firmware defaults. Always complete Sections 2 and 3 before starting your first print.

---

## 2. Mandatory Procedure: Hot-Bed Leveling (60 °C) & Z-Offset Saving

1. **Preheat & Clean:**
   - Preheat the bed to **60 °C** (the nozzle is automatically managed at **140 °C** by `PREHEAT_BEFORE_LEVELING`, preventing oozing onto the PEI sheet).
   - Wait **5–10 minutes** for thermal soak and wipe any filament residue off the nozzle tip.
2. **Run Auto Bed Leveling (7×7 ABL — 49 Points):**
   - From the touchscreen, open **Level** and start `G29`. The printer will probe all **49 points (7×7)** while displaying live progress and representative values on the stock 6×6 screen grid.
   - Upon completion of `G29`, the full 7×7 mesh is **automatically saved and verified in EEPROM**.
3. **Calibrate & Save Z-Offset:**
   - After probing finishes, the nozzle moves to bed center (`Z = 0.1 mm`): adjust the Z-Offset using an A4 sheet of paper (`0.01 mm` / `0.1 mm` steps) and tap **Back / Save** to store it in EEPROM.
   - You can also fine-tune the Z-Offset live during the first layer via `BABYSTEP_ZPROBE_OFFSET`: every micro-adjustment updates `M851 Z` directly, ready to save.

---

## 3. Quick Guide to the 3 Included `.gcode` Files

Copy the three files extracted from the **`Neptune-3-Pro-Firmware`** artifact to your microSD card and print them in order:

1. **`01_reset_eeprom.gcode`** — *Run once right after flashing:*
   - Runs `M502` → `M500` → `M503` to cleanly initialize the EEPROM and confirms with a beep.
2. **`02_pid_autotune_60_210.gcode`** — *Full PID calibration (PLA):*
   - Centers the nozzle at `Z = 15 mm`, turns the part-cooling fan to 100%, runs `M303 E0 S210 C8 U1` (hotend 210 °C), turns the fan off, runs `M303 E-1 S60 C8 U1` (bed 60 °C), and saves automatically to EEPROM with `M500`.
3. **`03_fluidity_arc_infill_stress_test.gcode`** — *Real-world fluidity & mesh stress test (PLA, 210 °C / 60 °C, `235 × 232 mm`):*
   - **Stage 1 (7×7 First-Layer Grid):** `225 × 225 mm` calibration grid to verify uniform first-layer adhesion left-to-right across the new 7×7 mesh.
   - **Stage 2 (High-Speed `G2`/`G3` Arcs):** concentric CW/CCW circles at `60 → 120 → 180 mm/s` to verify smooth motion with zero stutters or skipped curves.
   - **Stage 3 (Fast Gyroid Infill):** two high-speed Gyroid layers stressing `FT_MOTION POLY5`, `LIN_ADVANCE`, and `BLOCK_BUFFER_SIZE 32` together.

---

## 4. Recommended OrcaSlicer Settings

| OrcaSlicer Parameter | Recommended Value | Notes |
| :--- | :--- | :--- |
| **G-code flavor** | **`Marlin 2`** | Native Marlin 2.1.x dialect |
| **Printable area** | **`235 × 232 mm`** (Max Z `280 mm`) | Matches Neptune 3 Pro `X_BED_SIZE` / `Y_BED_SIZE` limits |
| **Z-Hop when retracting** | **`0.4 mm`** | Prevents nozzle collisions with infill/prints during travel moves |
| **Arc fitting (`G2`/`G3`)** | **Supported (`ARC_SUPPORT` ENABLED)** | Native `G2`/`G3` balanced at `0.5–1.0 mm` with `BLOCK_BUFFER_SIZE 32` and PLR disabled |
| **Start G-code (ABL Mesh)** | `G28` followed by **`M420 S1`** | Explicitly activates the saved 7×7 EEPROM mesh at print start |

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
