"""
BusTimingSink — the lap timer's results on the TelemetryBus, for everything
that listens there: the dash's lap display, the MQTT uplink (lap number), the
session record (backend/recording/drive_store.py stores each lap) and the
timing bridge of the race strip.

Topics (docs/superpowers/specs/2026-10-07-menu-glowne-design.md §2.5):
  event/timing_reset    {track: name | None, sectors: n}       armed (n sectors) / disarmed (0)
  event/lap_started     {lap_num, t}                           t = sample time (GPS time of
                                                               week, s) — not the wall clock
  event/sector_crossed  {lap_num, sector, sector_time}         sector 1-based
  event/lap_completed   {lap_num, lap_time, sectors: [...], s1, s2, s3, valid, certain, best_lap_time}
                        sectors: one per sector, None = gate missed; s1..s3 = the
                        first three, as the old lap timer sent them (dash, MQTT)
  sensor/gps_lap_distance   m from the start/finish
  sensor/gps_track_progress 0..1 of the lap (0 on a track without a centre line)
  sensor/gps_delta_best     s against the best lap (+ = slower) — only when known
"""
from typing import Optional

from backend.timing.base import LapResult
from backend.tracks.model import Track


class BusTimingSink:
    """TimingSink publishing on a bus (anything with publish(topic, data))."""

    def __init__(self, bus):
        self._bus = bus

    def reset(self, track: Optional[Track]) -> None:
        self._bus.publish("event/timing_reset", {
            "track": track.name if track is not None else None,
            "sectors": track.sector_count() if track is not None else 0,
        })

    def lap_started(self, lap_number: int, t: float) -> None:
        self._bus.publish("event/lap_started", {"lap_num": lap_number, "t": t})

    def sector_completed(self, lap_number: int, sector: int, sector_time: float, t: float) -> None:
        self._bus.publish("event/sector_crossed", {
            "lap_num": lap_number, "sector": sector, "sector_time": sector_time})

    def lap_completed(self, result: LapResult) -> None:
        sectors = list(result.sectors)
        s1, s2, s3 = (sectors + [None, None, None])[:3]
        self._bus.publish("event/lap_completed", {
            "lap_num": result.lap_number,
            "lap_time": result.lap_time,
            "sectors": sectors,
            "s1": s1, "s2": s2, "s3": s3,
            "valid": result.valid,
            "certain": result.certain,
            "best_lap_time": result.best_lap_time,
        })

    def progress(self, lap_number: int, distance_m: float, fraction: float,
                 delta_s: Optional[float]) -> None:
        self._bus.publish("sensor/gps_lap_distance", distance_m)
        self._bus.publish("sensor/gps_track_progress", fraction)
        if delta_s is not None:
            self._bus.publish("sensor/gps_delta_best", delta_s)
