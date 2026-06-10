# Cadence — Bill of Materials (~$165)

| Part | Role | ~Cost |
|---|---|---|
| Raspberry Pi 5, 8 GB + PSU + SD | anchor brain | $95 |
| USB speakerphone (mic + speaker combo) | voice in/out, zero driver pain | $25 |
| DRV2605L breakout ×2 (Adafruit 2305) | haptic drivers (wrist + desk) | $16 |
| LRA coin motor ×2 (e.g. VLV101040A class) | the actual taps | $6 |
| Seeed XIAO ESP32-S3 | wrist MCU (built-in LiPo charging) | $8 |
| 150 mAh 1S LiPo (JST-PH or solder pads) | wrist battery | $6 |
| 12-LED NeoPixel/WS2812 ring | peripheral progress arc | $10 |
| Rotary encoder w/ push (EC11) | tactile input | $3 |
| Strap, printed enclosures, wire, heatshrink | body | ~$10 |

## Wiring — desk anchor (the Pi itself)

| Pi pin (BCM) | Goes to |
|---|---|
| SDA1 / SCL1 (GPIO 2 / 3) | DRV2605L SDA / SCL (addr 0x5A) |
| 3V3 + GND | DRV2605L VIN/GND; LRA to DRV OUT+ / OUT− |
| GPIO 10 (SPI MOSI) | NeoPixel ring DIN (level-shift to 5 V recommended) |
| 5 V + GND | NeoPixel ring power (inject at the ring) |
| GPIO 17 / 27 | rotary encoder A / B |
| GPIO 22 | encoder push button → GND |
| USB-A | speakerphone |

Pi 5 note: drive the ring over **SPI**, not PWM — the classic `rpi_ws281x`
PWM path is unreliable on the RP1 I/O chip. `led_ring.py` already encodes
WS2812 frames as SPI bits. Enable I2C + SPI: `sudo raspi-config` → Interfaces.

## Wiring — Pulse wrist unit

| XIAO ESP32-S3 | Goes to |
|---|---|
| D4 (SDA) / D5 (SCL) | DRV2605L SDA / SCL |
| 3V3 + GND | DRV2605L VIN/GND; LRA to OUT+ / OUT− |
| D1 | tactile button → GND (internal pull-up) |
| BAT+ / BAT− pads | 150 mAh LiPo (XIAO has onboard charging via USB-C) |

Mount the LRA flat against the strap with a dab of VHB tape — coupling to
skin matters more than motor strength.

## Verify the waveform IDs

`grammar.py` indexes the DRV2605L ROM library by the common Adafruit/TI
table. Before trusting muscle memory to them, run
`python -m cadence signal <NAME>` for each signal with the wrist on and
confirm each pattern feels distinct. Adjust IDs in one place: `grammar.py`.
