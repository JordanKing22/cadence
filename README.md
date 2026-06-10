# CADENCE

**A local-first external executive function system.** A learnable haptic language, an ambient
time engine, and a graduated-autonomy agent — running on a Raspberry Pi, with a BLE wrist unit.
Built for ADHD/ASD brains that need the nudge *in the body*, not on a screen.

Most ADHD tools attack task **initiation** with **visual** timers. Cadence inverts that:
it is designed around the moment of **switching state** — transitions first, prospective
memory second, time blindness third — and it deliberately routes around the screen.

```
        ┌──────────── WRIST UNIT: "Pulse" ────────────┐
        │ XIAO ESP32-S3 · DRV2605L · LRA · button     │
        │ 150 mAh LiPo · BLE GATT                     │
        └─────────────────────┬───────────────────────┘
                         BLE  │  patterns down · taps up
┌─────────────────────────────┴───────────────────────────────┐
│        DESK ANCHOR  =  Raspberry Pi 5 in an enclosure       │
│  scheduler · task graph · agent + trust ladder              │
│  faster-whisper STT · Piper TTS · desk haptics · LED ring   │
│  Google Calendar sync · presence detection · Ollama         │
└─────────────────────────────────────────────────────────────┘
```

## The four ideas

1. **A haptic grammar, not notifications.** Ten distinct vibration patterns whose *shape*
   carries meaning (`HORIZON`, `APPROACH`, `BRINK`, `CUT`, `DRIFT`, `RECALL`, `QUARTER`,
   `WRAP`, `LAUNCH`, `OK`). After a week they become pre-attentive.
2. **The split-channel rule.** Haptics carry *category*. Audio carries *content*. Light is
   peripheral state only — never required reading.
3. **Graduated autonomy.** Agent playbooks start in propose-only mode and *earn* silent
   execution after 5 consecutive unedited approvals. Any correction demotes them.
4. **Local-first.** Audio never leaves the device. No subscription. Hackable.

Full rationale: [`docs/design-spec.md`](docs/design-spec.md)

## Quickstart — sim mode (no hardware, any machine)

```bash
cd anchor
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
python -m cadence demo --sim       # fires a full transition ramp against a fake calendar
```

You'll see the wrist/desk/LED/voice channels printed as they fire, and you can ACK nudges
by pressing Enter. Other useful commands:

```bash
python -m cadence signal CUT --sim     # fire any single signal (hardware bring-up too)
python -m cadence run --sim            # full daemon: metronome + agent + console
python -m cadence say "stand up" --sim
```

The setup console (approval queue, pattern reference) runs at `http://localhost:8765`
when the `console` extra is installed: `pip install -e ".[console]"`.

## Running on the Pi

1. Flash Raspberry Pi OS (64-bit, Bookworm), clone this repo.
2. `sudo deploy/install.sh` — installs mosquitto, the venv, and the systemd unit.
3. Copy `anchor/config.example.yaml` → `anchor/config.yaml`, fill in your wrist MAC,
   phone MAC, ramp timings, and calendar settings.
4. Google Calendar: drop an OAuth `client_secret.json` into `anchor/` (Calendar API,
   Desktop-app credentials), then run `python -m cadence gcal-auth` once.
5. Optional local LLM: install [Ollama](https://ollama.com) and `ollama pull qwen2.5:7b`.
6. `sudo systemctl enable --now cadence`.

## Wrist firmware

PlatformIO project in [`firmware/pulse-wrist/`](firmware/pulse-wrist/). Wire a DRV2605L
(I2C) + LRA coin motor + one tactile button to a Seeed XIAO ESP32-S3, then:

```bash
cd firmware/pulse-wrist && pio run -t upload
```

The anchor finds it by the BLE name `CadencePulse` (or pin the MAC in config).

## Hardware

Bill of materials (~$165) and wiring notes: [`hardware/BOM.md`](hardware/BOM.md).

## Repo map

```
anchor/          Python service that runs on the Pi (also runs anywhere in --sim)
  cadence/
    grammar.py      the ten-signal haptic vocabulary
    engine/         metronome, transition ramps, time texture, prospective memory
    agent/          decompose → schedule → playbooks → trust ladder → morning brief
    outputs/        desk haptics, wrist BLE, LED ring, voice (all sim-capable)
    inputs/         buttons/encoder, push-to-talk STT
    sync/           Google Calendar, WiFi/BLE presence
    console/        FastAPI approval queue + pattern reference
  playbooks/     YAML routines the agent runs (and earns autonomy on)
firmware/        ESP32-S3 wrist unit (PlatformIO)
deploy/          install script + systemd unit
docs/            design spec v0.1
```

## Status

v0.1 scaffold — Phase 0/1 of the [roadmap](docs/design-spec.md#11-build-roadmap).
Honest TODOs are marked in code. The sim path is fully wired; hardware drivers
degrade gracefully when their libraries or buses are absent.

## License

MIT — see [LICENSE](LICENSE).
