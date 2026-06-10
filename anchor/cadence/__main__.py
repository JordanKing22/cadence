"""Cadence CLI.

    cadence run [--sim]        full daemon: metronome + agent + console
    cadence demo [--sim]       sim a transition ramp end-to-end, interactively
    cadence signal CUT --sim   fire any single grammar signal (hardware bring-up)
    cadence say "text" --sim   speak through the voice channel
    cadence gcal-auth          one-time Google Calendar OAuth
"""
from __future__ import annotations

import argparse
import logging
import threading
import time
from datetime import datetime, timedelta

from . import __version__, config
from .agent import Agent
from .bus import make_bus
from .engine.memory import MemoryEngine
from .engine.metronome import Metronome
from .engine.timetexture import TimeTexture
from .engine.transitions import TransitionEngine
from .inputs.buttons import DeskInputs
from .inputs.stt import Stt
from .outputs import OutputHub
from .store import Store
from .sync.gcal import make_calendar
from .sync.presence import PresenceWatcher


class _EmptyCalendar:
    def today_blocks(self):
        return []


def _build(cfg, *, ephemeral: bool = False, calendar=None):
    bus = make_bus(cfg)
    store = Store(":memory:" if ephemeral else config.ANCHOR_DIR / "cadence.db")
    calendar = calendar or make_calendar(cfg)
    metro = Metronome(bus, store, cfg, calendar)
    outputs = OutputHub(bus, cfg)
    metro.transitions = TransitionEngine(bus, store, metro, cfg)
    metro.texture = TimeTexture(bus, metro, cfg)
    MemoryEngine(bus, store, metro, cfg)
    inputs = DeskInputs(cfg, bus, Stt(cfg))
    agent = Agent(bus, store, metro, cfg)
    presence = PresenceWatcher(cfg, bus)
    return bus, store, metro, outputs, inputs, agent, presence


def _start_console(cfg, store, agent, bus) -> None:
    try:
        import uvicorn

        from .console.app import create_app
    except ImportError:
        logging.getLogger("cadence").info(
            "console extra not installed (pip install -e '.[console]')")
        return
    app = create_app(store, agent.trust, list(agent.playbooks), bus)
    threading.Thread(
        target=uvicorn.run, daemon=True, name="console",
        kwargs=dict(app=app, host=cfg.get("console.host", "0.0.0.0"),
                    port=int(cfg.get("console.port", 8765)), log_level="warning"),
    ).start()
    logging.getLogger("cadence").info(
        "console at http://%s:%s", cfg.get("console.host", "0.0.0.0"),
        cfg.get("console.port", 8765))


def cmd_run(cfg) -> None:
    bus, store, metro, outputs, inputs, agent, presence = _build(cfg)
    outputs.start()
    inputs.start()
    presence.start()
    metro.start()
    _start_console(cfg, store, agent, bus)
    print(f"cadence {__version__} running ({'sim' if cfg.sim else 'hardware'}). Ctrl-C to stop.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nbye.")


def cmd_demo(cfg) -> None:
    bus, store, metro, outputs, inputs, agent, _ = _build(
        cfg, ephemeral=True, calendar=_EmptyCalendar())
    now = datetime.now().astimezone()
    store.upsert_block({
        "id": "demo-standup", "title": "Demo standup",
        "start": (now + timedelta(seconds=75)).isoformat(),
        "end": (now + timedelta(seconds=200)).isoformat(),
        "kind": "meeting", "location": "the kitchen", "source": "calendar",
    })
    outputs.start()
    inputs.start()
    metro.start()
    print(
        "\n  ─── CADENCE DEMO " + "─" * 44 + "\n"
        "  A fake meeting starts in 75 s. Watch the ramp:\n"
        "    BRINK (~15 s) → CUT + landing strip (75 s) → DRIFT if you ignore it\n"
        "    QUARTER ticks · WRAP at the end\n"
        "  Controls: [Enter]=ACK · 5=“five more minutes” · m <text>=voice memo\n"
        "  Try:  m when I get home take creatine\n"
        "  " + "─" * 60 + "\n")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("\nbye.")


def cmd_signal(cfg, name: str) -> None:
    from .grammar import SIGNALS

    name = name.upper()
    if name not in SIGNALS:
        raise SystemExit(f"unknown signal {name!r}; one of {', '.join(SIGNALS)}")
    bus = make_bus(cfg)
    outputs = OutputHub(bus, cfg)
    outputs.start()
    speak = {"CUT": "Stand up — this is what CUT sounds like.",
             "RECALL": "This is a memory firing."}.get(name)
    bus.publish("signal/fire", {"name": name, "speak": speak})
    time.sleep(2.5)  # let device threads finish


def cmd_say(cfg, text: str) -> None:
    bus = make_bus(cfg)
    OutputHub(bus, cfg)
    bus.publish("say", {"text": text})
    time.sleep(1.0)


def cmd_gcal_auth(cfg) -> None:
    from .sync.gcal import GcalCalendar

    GcalCalendar(cfg).auth()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="cadence", description=__doc__)
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--sim", action="store_true", help="force sim mode")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("demo")
    p_sig = sub.add_parser("signal")
    p_sig.add_argument("name")
    p_say = sub.add_parser("say")
    p_say.add_argument("text")
    sub.add_parser("gcal-auth")

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="  %(name)-20s %(message)s")
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    cfg = config.load(args.config, force_sim=args.sim or args.cmd == "demo")
    {
        "run": lambda: cmd_run(cfg),
        "demo": lambda: cmd_demo(cfg),
        "signal": lambda: cmd_signal(cfg, args.name),
        "say": lambda: cmd_say(cfg, args.text),
        "gcal-auth": lambda: cmd_gcal_auth(cfg),
    }[args.cmd]()


if __name__ == "__main__":
    main()
