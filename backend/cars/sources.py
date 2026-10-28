"""
sources.py — start the data sources a car profile lists and work out which
channels the car really has. One channel = one source: a key announced by two
sources goes to the first in the profile (logged) unless the profile says
"skip" for it.
"""
from dataclasses import dataclass, field
import logging

log = logging.getLogger(__name__)


def _toyota(bus, spec, cfg):
    from backend.data_sources.toyota_poll_service import ToyotaPollService
    port = spec.get("port", "auto")
    return ToyotaPollService(bus, cfg.get("OBD_PORT", "") if port == "auto" else port)

def _racebox(bus, spec, cfg):
    from backend.data_sources.racebox_service import RaceBoxService
    return RaceBoxService(bus, address=cfg.get("RACEBOX_ADDRESS") or None,
                          name_prefix=cfg.get("RACEBOX_NAME_PREFIX", "RaceBox"),
                          log_every=cfg.get("RACEBOX_LOG_EVERY", 300.0))

def _tpms(bus, spec, cfg):
    from backend.data_sources.tpms_service import TPMSService
    return TPMSService(bus, cfg.get("RTL433_ARGS", []), cfg.get("TPMS_ID_MAP", {}))

def _pico(bus, spec, cfg):
    from backend.data_sources.can_service import CANService
    return CANService(bus, cfg.get("CAN_INTERFACE", "can0"), cfg.get("CAN_BITRATE", 500000))

def _sim(bus, spec, cfg):
    from backend.data_sources.sim.service import SimService
    return SimService(bus, cfg)

FACTORIES = {"toyota_poll": _toyota, "racebox": _racebox, "tpms_rtl433": _tpms,
             "pico_can": _pico, "sim": _sim}
_SWITCH = {"racebox": "RACEBOX_ENABLED"}


class _SourceBus:
    """The bus as one source sees it: sensor/<key> it doesn't own is dropped,
    so a skipped or duplicate channel has exactly one publisher."""

    def __init__(self, bus):
        self._bus = bus
        self.blocked: set = set()

    def publish(self, topic, data=None):
        if topic.startswith("sensor/") and topic[7:] in self.blocked:
            return
        self._bus.publish(topic, data)

    def __getattr__(self, name):          # subscribe etc. go to the real bus
        return getattr(self._bus, name)


@dataclass
class StartedSources:
    services: dict = field(default_factory=dict)   # type → service
    available: set = field(default_factory=set)
    owner: dict = field(default_factory=dict)      # key → type

    def stop(self):
        for svc in self.services.values():
            try:
                svc.stop()
            except Exception as e:
                log.warning(f"[car] stop error: {e}")


def start_sources(profile, bus, cfg: dict) -> StartedSources:
    st = StartedSources()
    for spec in profile.sources:
        kind = spec.get("type", "")
        if kind in _SWITCH and not cfg.get(_SWITCH[kind], True):
            log.info(f"[car] source {kind} off ({_SWITCH[kind]}=0)")
            continue
        factory = FACTORIES.get(kind)
        if factory is None:
            log.warning(f"[car] source type {kind!r} not available on this build — skipped")
            continue
        sbus = _SourceBus(bus)
        svc = factory(sbus, spec, cfg)
        skip = set(spec.get("skip", []))
        announced = svc.channels()
        sbus.blocked = announced & skip
        for k in sorted(announced - skip):
            if k in st.owner:
                log.info(f"[car] {k} announced by {st.owner[k]} and {kind} — using {st.owner[k]}")
                sbus.blocked.add(k)
            else:
                st.owner[k] = kind
        st.services[kind] = svc
        svc.start()
    st.available = set(st.owner)
    log.info(f"[car] {profile.name}: {len(st.available)} channels from {', '.join(st.services) or 'nothing'}")
    return st
