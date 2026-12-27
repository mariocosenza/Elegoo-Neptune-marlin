# Elegoo Neptune 3 Pro — Marlin 2.1.x Stable Fork

Firmware Marlin 2.1.x dedicato e pronto all'uso per **Elegoo Neptune 3 Pro** (scheda `ZNP Robin Nano DW` / `STM32F401RC`, 224 KiB Flash utili post-bootloader + 4 KB EEPROM I2C esterna), derivato da `vehystrix/Elegoo-Neptune-marlin` (`Neptune3P`).

### Caratteristiche principali di questa build
- **Profilo `NEPTUNE_3_PRO` unico di default** (`Marlin/Configuration.h`): piatto `235 × 232 mm`, E-steps `380`, compilabile direttamente con `pio run -e MKS_E3_V2` senza flag `-D` esterni.
- **Mesh ABL interna 7×7 (49 punti) con visualizzazione nativa sul display stock 6×6 (nessun flash schermo richiesto):**
  - Il motore bilineare di Marlin sonda e usa tutti i **49 punti reali (7×7)** per una compensazione Z ad alta precisione sull'intero piatto PEI.
  - Il driver display (`Marlin/src/lcd/extui/dgus/elegoo/DGUSDisplayDef.cpp` e `G29.cpp`) mappa in modo sicuro i 49 punti sui **36 slot (`0..35`)** del display stock TJC/DWIN (campionamento rappresentativo `[0, 1, 2, 4, 5, 6]`), prevenendo qualsiasi scrittura fuori indice senza dover aggiornare il firmware dello schermo.
- **Salvataggio EEPROM automatico e verificato dopo l'ABL:** al completamento di `G29` da touchscreen (`RTS_AutoBedLevelPage()`), il firmware valida la mesh (`leveling_is_valid()`), aggiorna i 36 valori sul display e chiama automaticamente `settings.save()`, verificandone il ritorno booleano su seriale (`echo:EEPROM save OK` / `Error:EEPROM save FAILED`) e con popup TJC (`err_sdwrite`) in caso di errore. La stessa verifica protegge il salvataggio dello Z-Offset.
- **Zero impuntamenti CPU (`POWER_LOSS_RECOVERY` disabilitato + Seriale DWIN & Buffer ottimizzati):**
  - **`POWER_LOSS_RECOVERY` disabilitato intenzionalmente** (`Marlin/Configuration_adv.h`): elimina le scritture periodiche sulla microSD e gli interrupt sul bus SPI durante i movimenti rapidi, azzerando micro-pause e *blob* sui perimetri e liberando ~6 KB di Flash.
  - **Ottimizzazione seriale DWIN (`115200` bps):** la telemetria periodica verso lo schermo (`EachMomentUpdate()`) viene temporaneamente differita quando il buffer del planner scende sotto il 50% durante stampe ad alta densità, evitando che lo schermo rallenti `planner.buffer_line()`.
  - **Motion & Buffer bilanciati:** `ARC_SUPPORT` (`G2`/`G3`, `0.5–1.0 mm`), `FT_MOTION` (`POLY5`), `LIN_ADVANCE`, `BLOCK_BUFFER_SIZE 32`, `BUFSIZE 16`, `TX_BUFFER_SIZE 32`, `RX_BUFFER_SIZE 128` e `SD_CHECK_AND_RETRY`.
- **Sicurezza, Usabilità e Host:** `BABYSTEPPING` + `BABYSTEP_ZPROBE_OFFSET` + `BABYSTEP_ALWAYS_AVAILABLE` (Z-Offset live sincronizzato con `M851 Z`), `PARK_HEAD_ON_PAUSE` (`X10 Y10 Z+15 mm`), lunghezze cambio filamento Direct Drive (`70 mm`), `PIDTEMPBED`, `HOST_ACTION_COMMANDS` + `HOST_PROMPT_SUPPORT` (OctoPrint / Octo4a / Mainsail / Pronterface), preriscaldamento ABL coerente (`60 °C` piatto / `140 °C` ugello).
- **Occupazione memoria verificata (`MKS_E3_V2` / `STM32F401RC`):** **RAM `41.1%`** (26.940 / 65.536 byte, limite `≤ 85%`) e **Flash `93.1%`** (213.560 / 229.376 byte; `.bin` `214.064` byte, oltre 15 KiB liberi, limite `≤ 97%`).
- **CI/CD & Test automatici** (`.github/workflows/build-neptune-3-pro.yml` + `tests/fluidity_stress_test.py`): compila con PlatformIO, valida configurazione/limiti di memoria e pubblica l'artifact **`Neptune-3-Pro-Firmware`** con binario + 3 G-code di calibrazione e stress test.

---

## 1. Download e Flash via microSD

1. **Scarica il pacchetto `Neptune-3-Pro-Firmware`:**
   - Dalla scheda **Actions → Build Elegoo Neptune 3 Pro Firmware**, apri l'ultima esecuzione riuscita e scarica l'artifact ZIP **`Neptune-3-Pro-Firmware`**.
   - Lo ZIP contiene:
     - `ZNP_ROBIN_NANO.bin` (firmware stampante)
     - `01_reset_eeprom.gcode`
     - `02_pid_autotune_60_210.gcode`
     - `03_fluidity_arc_infill_stress_test.gcode`
   - Per compilare in locale: `pio run -e MKS_E3_V2` (binario in `.pio/build/MKS_E3_V2/ZNP_ROBIN_NANO.bin`).
2. **Prepara la microSD:**
   - Formatta una microSD (≤ 32 GB) in **FAT32** con unità di allocazione **4096 byte**.
   - Copia `ZNP_ROBIN_NANO.bin` nella **root** della microSD (insieme ai tre file `.gcode` di utilità).
3. **Esegui il flash:**
   - Spegni la stampante, inserisci la microSD nello slot della scheda madre e riaccendi.
   - Attendi il completamento dell'aggiornamento (~15–30 s), poi **rimuovi `ZNP_ROBIN_NANO.bin`** dalla microSD per evitare riflash ai riavvii successivi.

> **Nota (`EEPROM_INIT_NOW`):** al primo avvio dopo il flash la EEPROM viene reinizializzata. Esegui sempre i passaggi della sezione 2 e 3 prima della prima stampa.

---

## 2. Procedura obbligatoria: Livellamento a piatto caldo (60 °C) e salvataggio Z-Offset

1. **Preriscaldamento e pulizia:**
   - Preriscalda il piatto a **60 °C** (l'ugello viene gestito automaticamente a **140 °C** da `PREHEAT_BEFORE_LEVELING`, evitando colature sul piatto PEI).
   - Attendi **5–10 minuti** per l'equilibrio termico e pulisci la punta dell'ugello.
2. **Avvio Auto Bed Leveling (ABL 7×7 — 49 punti):**
   - Dal touchscreen seleziona **Level** e avvia `G29`. La stampante sonderà tutti i **49 punti (7×7)** mostrando l'avanzamento e i valori rappresentativi sulla griglia stock 6×6 dello schermo.
   - Al completamento di `G29`, la mesh 7×7 completa viene **salvata automaticamente e verificata in EEPROM**.
3. **Calibrazione e salvataggio dello Z-Offset:**
   - Al termine del probing l'ugello si posiziona al centro (`Z = 0.1 mm`): regola lo Z-Offset con foglio A4 (`0.01 mm` / `0.1 mm`) e premi **Indietro / Salva** per memorizzare in EEPROM.
   - Durante la stampa del primo layer puoi rifinire lo Z-Offset dal vivo grazie a `BABYSTEP_ZPROBE_OFFSET`: le micro-regolazioni aggiornano direttamente `M851 Z` pronto da salvare.

---

## 3. Uso rapido dei 3 file `.gcode` inclusi nel pacchetto

Copia i tre file estratti dall'artifact **`Neptune-3-Pro-Firmware`** sulla microSD ed eseguili come normali stampe nell'ordine indicato:

1. **`01_reset_eeprom.gcode`** — *Da lanciare una volta subito dopo il flash:*
   - Esegue `M502` → `M500` → `M503` per inizializzare la EEPROM in modo pulito e confermare con un beep.
2. **`02_pid_autotune_60_210.gcode`** — *Calibrazione PID completa (PLA):*
   - Porta l'ugello al centro a `Z = 15 mm`, attiva la ventola al 100% ed esegue `M303 E0 S210 C8 U1` (ugello 210 °C), poi spegne la ventola ed esegue `M303 E-1 S60 C8 U1` (piatto 60 °C), salvando automaticamente in EEPROM con `M500`.
3. **`03_fluidity_arc_infill_stress_test.gcode`** — *Stress test reale (PLA, 210 °C / 60 °C, `235 × 232 mm`):*
   - **Fase 1 (Primo Layer 7×7):** griglia di calibrazione su `225 × 225 mm` per verificare l'uniformità della nuova mesh 7×7 da sinistra a destra.
   - **Fase 2 (Archi `G2`/`G3` ad alta velocità):** cerchi concentrici CW/CCW a `60 → 120 → 180 mm/s` per verificare fluidità senza scatti né curve saltate.
   - **Fase 3 (Infill Gyroid veloce):** due layer di Gyroid ad alta velocità per stressare insieme `FT_MOTION POLY5`, `LIN_ADVANCE` e il buffer `BLOCK_BUFFER_SIZE 32`.

---

## 4. Impostazioni consigliate per OrcaSlicer

| Parametro OrcaSlicer | Valore consigliato | Note |
| :--- | :--- | :--- |
| **G-code flavor (Dialetto)** | **`Marlin 2`** | Dialetto nativo del firmware Marlin 2.1.x |
| **Area di stampa** | **`235 × 232 mm`** (Z max `280 mm`) | Corrisponde ai limiti `X_BED_SIZE` / `Y_BED_SIZE` della Neptune 3 Pro |
| **Z-Hop when retracting** | **`0.4 mm`** | Previene urti dell'ugello sul pezzo/infill durante i travel |
| **Arc fitting (`G2`/`G3`)** | **Attivabile (`ARC_SUPPORT` ABILITATO)** | Supporto nativo `G2`/`G3` bilanciato (`0.5–1.0 mm`) con `BLOCK_BUFFER_SIZE 32` e PLR disabilitato |
| **Start G-code (Mesh ABL)** | `G28` seguito da **`M420 S1`** | Attiva esplicitamente la mesh 7×7 salvata in EEPROM a inizio stampa |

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
