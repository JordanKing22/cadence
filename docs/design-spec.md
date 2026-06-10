# CADENCE — Design Specification v0.1

*A local-first external executive function system: a learnable haptic language, an ambient time engine, and a graduated-autonomy agent, running on a Raspberry Pi.*

Date: June 2026 · Status: pre-build · Target builder: one person, Python-strong, weekend-paced

---

## 1. Positioning — why this is original

Almost every ADHD tool on the market (Tiimo, Routinery, Llama Life, watch timers) attacks **task initiation** with **visual** timers and checklists. Your priority ranking inverts that completely: switching first, remembering second, time blindness third, initiation last. Cadence is therefore designed around the most under-served problem in the category — **the moment of changing state** — and deliberately routes around the screen.

Four load-bearing differentiators:

1. **A haptic grammar, not notifications.** A small vocabulary of distinct vibration patterns whose *shape* carries meaning. After ~a week, responses become pre-attentive — your body reacts before conscious processing gets a vote.
2. **The split-channel rule.** Haptics carry *category* ("a switch is coming"). Audio carries *content* ("standup in 2 — laptop to kitchen"). Light is *peripheral state only* — never required reading. This is the design answer to visual stimuli being your weak channel.
3. **Graduated autonomy.** Agent routines literally earn the right to act without asking (your "auto for routine, ask for new," made mechanical — see §8).
4. **Local-first and hackable.** All audio processed on-device, no subscription, open hardware. This is also the product story: privacy-respecting executive-function hardware doesn't exist yet.

---

## 2. System architecture

Key simplification: **the desk anchor IS the Raspberry Pi** in an enclosure. Only one wireless device exists (the wrist unit), which removes half the failure surface for v1.

```
        ┌──────────── WRIST UNIT: "Pulse" ────────────┐
        │ Seeed XIAO ESP32-S3 · DRV2605L · LRA motor  │
        │ tactile button · 150 mAh LiPo · BLE GATT    │
        └─────────────────────┬───────────────────────┘
                         BLE  │  patterns down · taps up
┌─────────────────────────────┴───────────────────────────────┐
│        DESK ANCHOR: "Anchor"  =  Raspberry Pi 5 (8 GB)      │
│                                                             │
│  Core      scheduler (APScheduler) · task graph (SQLite)    │
│            agent runtime · trust ledger                     │
│  Voice     USB speakerphone → faster-whisper (STT)          │
│            Piper (TTS) → same speaker                       │
│  Body      DRV2605L + LRA on I2C (desk thump)               │
│            12-LED NeoPixel ring (peripheral glow, via SPI)  │
│            rotary encoder + push button (GPIO)              │
│  Sync      Google Calendar (OAuth device flow)              │
│            phone-on-WiFi presence · wrist BLE RSSI          │
│  Brain     Ollama (Qwen2.5-7B) local · optional API model   │
└─────────────────────────────────────────────────────────────┘
```

Daily use is entirely screen-free. A small FastAPI web console exists for setup, pattern tuning, and the agent's approval queue only.

---

## 3. The haptic grammar

Patterns are composed from the DRV2605L's built-in ROM library of 123 waveform effects (clicks, double-clicks, ramps, buzzes), sequenced into short "words." Ten semantic units is the entire v1 vocabulary — small enough to become automatic, large enough to cover the day.

| Signal | Feels like | Means | Where |
|---|---|---|---|
| **HORIZON** | one soft, long pulse | a switch exists, ~10 min out | wrist |
| **APPROACH** | two heartbeat pairs | 5 min out | wrist |
| **BRINK** | triple rising clicks | 1 min out | wrist · ring → amber |
| **CUT** | sharp double-tap, both sites simultaneously | switch **now** | wrist + desk + earcon |
| **DRIFT** | single tick every ~75 s, slowly escalating | you've overrun, unacknowledged | wrist |
| **RECALL** | long–short–short signature | a memory is firing; audio has the payload | wrist → desk TTS |
| **QUARTER** | near-subliminal tick | 25 % of current block elapsed | desk only |
| **WRAP** | descending ramp | block over | both |
| **LAUNCH** | 3-2-1 rising count, then GO double-click | start ritual | wrist |
| **OK** | one soft click | acknowledged / received | echo on either |

Design rules: no pattern is reused for two meanings; urgency is encoded by *cross-body synchrony* (CUT fires on wrist and desk at once — physically impossible to attribute to imagination); and content is never vibrated, only spoken.

---

## 4. Transition engine — priority 1

The core loop. Every calendar event or scheduled block gets a **ramp**: HORIZON → APPROACH → BRINK → CUT, with lead times configurable per event class (meeting vs. task switch vs. leave-the-house).

**The landing strip.** The hard part of switching isn't stopping — it's the re-orientation cost on the far side. So at CUT, the anchor speaks exactly one sentence: destination + first physical action. *"Stand up — laptop to the kitchen — standup in two."* Naming the first physical motion collapses the decision space to zero.

**Leave-the-house mode.** For events with a location, ramps anchor to *departure time*, not event time. v1 uses fixed per-location lead times (stays fully local); a Maps travel-time API is an optional upgrade.

**Hyperfocus guardrail.** If DRIFT goes unacknowledged twice, escalate to cross-body CUT plus audio. If you double-tap "five more minutes," the agent silently reflows the next block to absorb the slip — a routine action it performs without asking (§8). Overruns get logged, not punished.

---

## 5. Right-moment memory — priority 2

Prospective memory, externalized.

**Capture:** hold the anchor button (or long-press the wrist) and speak: *"When I get home, take creatine."* *"Tomorrow morning, ask about the segment review."* faster-whisper transcribes locally; the agent parses it into `trigger → payload`.

**Trigger types:**
- `@time` — absolute or relative ("tomorrow morning")
- `@home` — phone joins home WiFi (ARP presence check)
- `@desk` — wrist-to-anchor BLE RSSI proximity
- `@after:event` — fires when a calendar event ends

**Fire:** RECALL pattern on the wrist grabs attention; the payload is *spoken* only when you're near the anchor speaker. If you're away, the wrist holds a "memo pending" state — a long-press reads the queue aloud once you're back in range. Payloads are never displayed or vibrated, only spoken at home: privacy by channel design.

---

## 6. Time made tangible — priority 3

Time blindness is treated as a sensory gap, so Cadence gives elapsed time a body:

- **Progress arc:** the LED ring fills around the dial as a block progresses — readable from peripheral vision, never demanding focus.
- **QUARTER ticks:** a barely-there desk pulse at each 25 % mark. You don't count them; you absorb them.
- **Time noise (optional):** a faint generative soundscape whose density thins as the block empties — the room itself sounds different at minute 5 versus minute 50.

Nothing in this section requires looking at or reading anything.

---

## 7. Launch ritual — priority 4

Lowest priority, smallest feature: LAUNCH countdown on the wrist, then the anchor speaks the task's first atomic action and optionally starts a low-key co-working audio loop ("I'll check on you in ten") — body doubling without a human.

---

## 8. The agent

### Loop

```
CAPTURE → DECOMPOSE → SCHEDULE → EXECUTE → REPORT
```

- **CAPTURE** — voice dumps, web console text, or calendar changes.
- **DECOMPOSE** — recursive breakdown into atomic actions ≤ 25 min, each tagged with context (`@desk`, `@home`, `@errand`) and an energy cost (deep / shallow / autopilot). Recursion continues until every leaf has an obvious first physical motion.
- **SCHEDULE** — gap-fills around fixed events, matching energy cost to your energy curve. Seeded with a dolphin-chronotype profile (deep work late morning and early evening, admin in the early-afternoon trough), then *learned*: acknowledgment latency on nudges is a passive energy sensor — slow acks at 2 pm teach the scheduler not to put deep work there.
- **EXECUTE** — runs playbooks (below).
- **REPORT** — a spoken morning brief; the approval queue holds anything it wasn't allowed to do alone.

### The trust ladder

Your autonomy answer, made mechanical. Every playbook carries an autonomy level:

- **L0 — propose:** action drafted, waits in the approval queue.
- **L1 — auto + log:** acts silently, reports in the morning brief.

A playbook starts at L0 and **auto-promotes to L1 after 5 consecutive unedited approvals**. Any correction demotes it back. The system's autonomy expands exactly as fast as it earns trust — "auto for routine, ask for new" as a self-adjusting property rather than a settings page.

### Starter playbooks

| Playbook | Schedule | Starts at |
|---|---|---|
| `morning_brief` | 07:05 weekdays (anchors the 7 AM wake) | L1 |
| `calendar_triage` | 06:00 weekdays | L0 → earns L1 |
| `decompose_inbox` | on capture | L0 |
| `stale_sweep` (tasks untouched > 7 d → defer/drop) | nightly | L0 |
| `weekly_packet` (review prep) | Sun 18:00 | L0 |
| `wind_down` (descending ramp toward sleep) | 22:30 | L1 |

```yaml
id: calendar_triage
trigger: cron "0 6 * * 1-5"
autonomy: 1            # earned after 5 clean runs
steps:
  - fetch: gcal.today
  - rule: meeting with no buffer -> insert 10-min gap   # routine: auto
  - rule: conflict or >5 meetings -> draft decline      # novel: propose
  - emit: brief.note
```

### Brain

Ollama running Qwen2.5-7B (q4) on the Pi 5 manages ~2–4 tok/s — fine for asynchronous playbook work, not for snappy conversation. Decomposition quality matters most, so the design allows an optional cloud model (e.g., the Anthropic API) *for decomposition calls only*, while all audio and presence data stay strictly on-device regardless.

---

## 9. Software stack

**Anchor (Pi, Python 3.12):** FastAPI (setup console + approval queue) · APScheduler (the metronome) · SQLite (task graph, trust ledger, nudge log) · Mosquitto + paho-mqtt (internal bus) · bleak (BLE central) · faster-whisper `small-int8` (STT) · Piper (TTS) · Google Calendar API · Ollama.

**Wrist firmware (PlatformIO / Arduino):** one BLE GATT service, two characteristics — *write* (pattern ID + intensity) and *notify* (tap / double-tap / long-press events). Deep sleep between connection intervals; target 2–4 days per charge.

**Bus topics:** `cadence/haptic/{wrist|desk}` · `cadence/led` · `cadence/say` · `cadence/input/{tap|encoder|ptt}` · `cadence/agent/{proposal|log}`.

---

## 10. Bill of materials (~$165)

| Part | Role | ~Cost |
|---|---|---|
| Raspberry Pi 5, 8 GB + PSU + SD | anchor brain | $95 |
| USB speakerphone (mic + speaker combo) | voice in/out, zero driver pain | $25 |
| DRV2605L breakout ×2 | haptic drivers (wrist + desk) | $16 |
| LRA coin motor ×2 | the actual taps | $6 |
| Seeed XIAO ESP32-S3 | wrist MCU (built-in LiPo charging) | $8 |
| 150 mAh LiPo | wrist battery | $6 |
| 12-LED NeoPixel ring | peripheral progress arc | $10 |
| Rotary encoder + button | tactile input | $3 |
| Strap, enclosure prints, wire | body | ~$10 |

---

## 11. Build roadmap

**Phase 0 — one weekend.** Pi + breadboarded desk haptic/LED/encoder. Pull today's Google Calendar. Transition ramps (HORIZON→CUT) with spoken landing strips. Ack button. *This alone services your #1 priority and is immediately life-changing.*

**Phase 1 — 2–3 weeks.** Wrist unit + BLE, cross-body CUT, voice capture → Whisper → agent decomposition with everything at L0 (propose-only).

**Phase 2.** Trust ladder promotion logic, presence triggers (@home/@desk), QUARTER/time-noise engine, ack-latency energy learning.

**Phase 3 — productize.** Custom PCB, printed enclosures, onboarding flow. Open-source the core, sell kits. The system logs its own efficacy (transition latency, overrun minutes, snooze rate) — which means the AI-PM portfolio story comes with *measured outcomes*, not vibes: "reduced average transition overrun from X to Y minutes over 6 weeks."

**Scope discipline:** if anything slips, cut in this order — time noise → launch ritual → presence triggers. Never cut the transition ramp or the trust ladder; they are the product.
