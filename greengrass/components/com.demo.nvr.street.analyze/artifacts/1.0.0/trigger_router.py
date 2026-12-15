"""Trigger rules for street.analyze.

Three sources:
- zone_dwell: same track in zone for ≥N seconds
- line_burst: ≥N line crossings within rolling window (here: anytime — short window suffices)
- manual: dashboard request via MQTT
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional


@dataclass
class Trigger:
    kind: str            # "zone_dwell" | "line_burst" | "manual"
    t: float
    request_id: Optional[str] = None
    cooldown_until: float = 0.0


class TriggerRouter:
    def __init__(self, zone_dwell_secs: int, line_burst_count: int,
                 cooldown_secs: float = 30.0) -> None:
        self.zone_dwell_secs = zone_dwell_secs
        self.line_burst_count = line_burst_count
        self.cooldown_secs = cooldown_secs
        self._track_first_seen: dict[int, float] = {}
        self._cooldown_until = 0.0

    def feed(self, now: float, tracks_in_zone: list, line_crossings: list) -> Optional[Trigger]:
        if now < self._cooldown_until:
            return None
        # zone_dwell tracking
        active_ids = {t["id"] for t in tracks_in_zone}
        for tid in list(self._track_first_seen):
            if tid not in active_ids:
                del self._track_first_seen[tid]
        for tid in active_ids:
            self._track_first_seen.setdefault(tid, now)
            if now - self._track_first_seen[tid] >= self.zone_dwell_secs:
                self._cooldown_until = now + self.cooldown_secs
                self._track_first_seen.clear()
                return Trigger(kind="zone_dwell", t=now)
        # line_burst (within current feed only — caller is responsible for windowing)
        if len(line_crossings) >= self.line_burst_count:
            self._cooldown_until = now + self.cooldown_secs
            return Trigger(kind="line_burst", t=now)
        return None

    def manual(self, now: float, request_id: str) -> Trigger:
        # manual triggers bypass cooldown
        return Trigger(kind="manual", t=now, request_id=request_id)
