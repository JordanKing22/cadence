# Cadence — Shopping List & Wiring (~$165 core · ~$190 with PSU, SD, sundries)

## Desk anchor

| Part | ~Price | Where to buy |
|---|---|---|
| Raspberry Pi 5, 8 GB | $80 | [Adafruit 5813](https://www.adafruit.com/product/5813) · [CanaKit](https://www.canakit.com/raspberry-pi-5-8gb.html) |
| Official 27 W USB-C PSU | $12 | [Adafruit 5814](https://www.adafruit.com/product/5814) |
| 32 GB microSD, A2-class | $8 | SanDisk/Samsung, anywhere |
| EMEET M0 USB speakerphone — mic + speaker in one, plug-and-play, no battery to babysit | ~$30 | [Amazon](https://www.amazon.com/USB-Speakerphone-Conference-Business-Microphones/dp/B07Q3D7F8S) |
| DRV2605L haptic driver breakout | $7.95 | [Adafruit 2305](https://www.adafruit.com/product/2305) |
| Vybronics VG1040003D LRA coin motor (170 Hz, 2.0 GRMS, 10 ms rise) | ~$4 | [DigiKey](https://www.digikey.com/en/products/detail/vybronics-inc/VG1040003D/10285886) |
| NeoPixel 12-LED ring | $7.50 | [Adafruit 1643](https://www.adafruit.com/product/1643) |
| 74AHCT125 level shifter (3.3 V → 5 V data for the ring) | $1.50 | [Adafruit 1787](https://www.adafruit.com/product/1787) |
| Rotary encoder with push button | $4.50 | [Adafruit 377](https://www.adafruit.com/product/377) |

## Pulse wrist unit

| Part | ~Price | Where to buy |
|---|---|---|
| Seeed XIAO ESP32-S3 (onboard LiPo charging) | $7.12 | [Seeed](https://www.seeedstudio.com/XIAO-ESP32S3-p-5627.html) · [Amazon](https://www.amazon.com/ESP32S3-2-4GHz-Dual-core-Supported-Efficiency-Interface/dp/B0BYSB66S5) |
| DRV2605L breakout (second one) | $7.95 | [Adafruit 2305](https://www.adafruit.com/product/2305) |
| Vybronics LRA coin motor (second one) | ~$4 | [DigiKey](https://www.digikey.com/en/products/detail/vybronics-inc/VG1040003D/10285886) |
| 150 mAh 1S LiPo, JST-PH | $5.95 | [Adafruit 1317](https://www.adafruit.com/product/1317) |
| 20 mm nylon watch strap + 3M VHB tape | ~$10 | Amazon, any |

## Sundries (~$8)

Silicone hookup wire (28–30 AWG), heatshrink, a JST-PH 2-pin lead for the
battery, headers if your XIAO came unsoldered.

**Easy-mode substitution:** if sourcing LRAs is friction, the
[Adafruit 1201 ERM disc](https://www.adafruit.com/product/1201) ($1.95) works
with the same DRV2605L — call `drv.use_ERM()` instead of `use_LRM()` and
select library 1. Softer, slower-rising feel; totally fine for Phase 0.
DigiKey's own guidance pairs these LRAs with the DRV2605 driver, which is
exactly what both units use.

## Wiring — desk anchor (the Pi itself)

| Pi pin (BCM) | Goes to |
|---|---|
| SDA1 / SCL1 (GPIO 2 / 3) | DRV2605L SDA / SCL (addr 0x5A) |
| 3V3 + GND | DRV2605L VIN/GND; LRA to DRV OUT+ / OUT− |
| GPIO 10 (SPI MOSI) | 74AHCT125 in → NeoPixel ring DIN |
| 5 V + GND | NeoPixel ring power (inject at the ring) |
| GPIO 17 / 27 | rotary encoder A / B |
| GPIO 22 | encoder push button → GND |
| USB-A | EMEET M0 speakerphone |

Pi 5 note: drive the ring over **SPI**, not PWM — the classic `rpi_ws281x`
PWM path is unreliable on the RP1 I/O chip. `led_ring.py` already encodes
WS2812 frames as SPI bits. Enable I2C + SPI: `sudo raspi-config` → Interfaces.

## Wiring — Pulse wrist unit

| XIAO ESP32-S3 | Goes to |
|---|---|
| D4 (SDA) / D5 (SCL) | DRV2605L SDA / SCL |
| 3V3 + GND | DRV2605L VIN/GND; LRA to OUT+ / OUT− |
| D1 | tactile button → GND (internal pull-up) |
| BAT+ / BAT− pads | 150 mAh LiPo (charges over the XIAO's USB-C) |

Mount the LRA flat against the strap with a dab of VHB tape — coupling to
skin matters more than motor strength.

## Verify the waveform IDs

`grammar.py` indexes the DRV2605L ROM library by the common Adafruit/TI
table. Before trusting muscle memory to them, run
`python -m cadence signal <NAME>` for each signal with the wrist on and
confirm each pattern feels distinct. Adjust IDs in one place: `grammar.py`.
