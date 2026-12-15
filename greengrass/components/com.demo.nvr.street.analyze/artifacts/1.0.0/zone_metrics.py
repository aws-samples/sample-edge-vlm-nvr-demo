"""Per-frame zone occupancy + dwell + line crossing tracker.
§4 (Edge Zone Model & Realtime Metrics)
"""
from __future__ import annotations
from typing import Sequence
from collections import deque
from dataclasses import dataclass, field
from typing import Dict


Point = tuple[float, float]
Polygon = Sequence[Point]


def point_in_polygon(p: Point, polygon: Polygon) -> bool:
    """Ray casting. Edges treated as inside.

    Uses normalized coordinates (0..1).
    """
    x, y = p
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        # On-edge: treat as inside
        if (yi == y and xi == x) or (yj == y and xj == x):
            return True
        if (yi > y) != (yj > y):
            x_intersect = (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi
            if x <= x_intersect:
                inside = not inside
        j = i
    return inside


@dataclass
class _TrackZoneState:
    """Per-track per-zone state."""
    entered_at: float | None = None
    last_seen: float = 0.0


@dataclass
class _ZoneState:
    """Per-zone aggregate state inside the window."""
    polygon: Polygon
    current_track_ids: set[int] = field(default_factory=set)
    entered_events: deque = field(default_factory=deque)        # (ts, tid)
    completed_dwells: deque = field(default_factory=deque)      # (end_ts, dwell_secs)


class ZoneMetrics:
    """Track tracks across zones, accumulate occupancy / dwell / line crossings.

    Coordinates are normalized 0..1. Window is sliding (default 60s).

    `update(now, tracks)` ingests one frame of tracks. Each track is a dict
    with at least {"id": int, "centroid": (cx, cy)}.

    `snapshot(now)` returns the per-spec §4.3 payload (without ts/window_secs/
    thing/role wrappers — caller adds those).
    """

    def __init__(self, zones: dict, line_pass: dict, window_secs: int = 60) -> None:
        self.window_secs = int(window_secs)
        self._zones: Dict[str, _ZoneState] = {
            zid: _ZoneState(polygon=list(z["polygon"])) for zid, z in zones.items()
        }
        self._line = dict(line_pass)
        self._crossings: deque = deque()
        self._last_centroid: Dict[int, tuple[float, float]] = {}
        self._track_zone_entry: Dict[int, Dict[str, float]] = {}
        self._last_seen: Dict[int, float] = {}
        # Per-frame (ts, active_track_count) samples — used to compute the
        # rolling-window peak of *de-duplicated* concurrent tracks. Avoids the
        # zone-sum double-counting bug and gives a true 60s peak instead of a
        # single-frame snapshot.
        self._concurrency_samples: deque = deque()

    def update(self, now: float, tracks: list) -> None:
        active_tids: set[int] = set()
        for t in tracks:
            tid = int(t["id"])
            cx, cy = t["centroid"]
            active_tids.add(tid)
            self._last_seen[tid] = now
            current_zones: set[str] = set()
            for zid, zstate in self._zones.items():
                if point_in_polygon((cx, cy), zstate.polygon):
                    current_zones.add(zid)
                    zstate.current_track_ids.add(tid)
            prev = self._track_zone_entry.get(tid, {})
            new_entry: Dict[str, float] = dict(prev)
            for zid in current_zones - set(prev.keys()):
                new_entry[zid] = now
                self._zones[zid].entered_events.append((now, tid))
            for zid in set(prev.keys()) - current_zones:
                dwell = now - prev[zid]
                self._zones[zid].completed_dwells.append((now, dwell))
                self._zones[zid].current_track_ids.discard(tid)
                del new_entry[zid]
            self._track_zone_entry[tid] = new_entry
            last = self._last_centroid.get(tid)
            if last is not None and self._line.get("direction") == "horizontal":
                y_line = float(self._line["y"])
                lx, ly = last
                if (ly < y_line and cy >= y_line) or (ly > y_line and cy <= y_line):
                    direction = "l2r" if cx >= lx else "r2l"
                    self._crossings.append((now, direction))
            self._last_centroid[tid] = (cx, cy)
        cutoff = now - self.window_secs
        stale = [tid for tid, ts in self._last_seen.items() if ts < cutoff]
        for tid in stale:
            self._last_seen.pop(tid, None)
            entries = self._track_zone_entry.pop(tid, {})
            for zid, ent_ts in entries.items():
                self._zones[zid].current_track_ids.discard(tid)
            self._last_centroid.pop(tid, None)
        # `current_track_ids`는 이 frame에 detect된 active track만 유지한다.
        # 그러지 않으면 ByteTrack이 occlusion·edge·재검출로 같은 사람에게
        # 새 ID를 할당할 때 옛 ID들이 60초 stale window까지 살아남아
        # `current` 카운트가 누적치처럼 부풀린다(예: 화면에 1명인데 87).
        for zstate in self._zones.values():
            zstate.current_track_ids &= active_tids
        # Sample frame-level concurrency (de-duplicated across zones).
        self._concurrency_samples.append((now, len(active_tids)))

    def _prune_window(self, now: float) -> None:
        cutoff = now - self.window_secs
        for zstate in self._zones.values():
            while zstate.entered_events and zstate.entered_events[0][0] < cutoff:
                zstate.entered_events.popleft()
            while zstate.completed_dwells and zstate.completed_dwells[0][0] < cutoff:
                zstate.completed_dwells.popleft()
        while self._crossings and self._crossings[0][0] < cutoff:
            self._crossings.popleft()
        while self._concurrency_samples and self._concurrency_samples[0][0] < cutoff:
            self._concurrency_samples.popleft()

    def snapshot(self, now: float) -> dict:
        self._prune_window(now)
        active_dwells_by_zone: Dict[str, list[float]] = {zid: [] for zid in self._zones}
        for tid, entries in self._track_zone_entry.items():
            for zid, entered_at in entries.items():
                if tid in self._zones[zid].current_track_ids:
                    active_dwells_by_zone[zid].append(round(now - entered_at, 2))
        zones_out: dict = {}
        for zid, zstate in self._zones.items():
            current = len(zstate.current_track_ids)
            entered = len(zstate.entered_events)
            dwells = [d for _, d in zstate.completed_dwells]
            avg_dwell = round(sum(dwells) / len(dwells), 2) if dwells else 0.0
            active_dwells = sorted(active_dwells_by_zone[zid], reverse=True)
            entry: dict = {
                "current": current,
                "avg_dwell_s": avg_dwell,
                "active_dwells_s": active_dwells,
                "longest_active_dwell_s": active_dwells[0] if active_dwells else 0.0,
            }
            if zid == "zone_aware":
                entry["passed_through_60s"] = entered
            else:
                entry["entered_60s"] = entered
            zones_out[zid] = entry
        l2r = sum(1 for _, d in self._crossings if d == "l2r")
        r2l = sum(1 for _, d in self._crossings if d == "r2l")
        denom = zones_out.get("zone_aware", {}).get("passed_through_60s", 0)
        # approach가 좌/우로 분리될 수 있어 funnel 계산은 합산 기준.
        # 기존 단일 zone_approach가 있으면 그 값을 쓰고, 없으면 left+right 합산.
        if "zone_approach" in zones_out:
            approach_entered = zones_out["zone_approach"]["entered_60s"]
            approach_dwell_zones = ["zone_approach"]
        else:
            approach_entered = (
                zones_out.get("zone_approach_left", {}).get("entered_60s", 0)
                + zones_out.get("zone_approach_right", {}).get("entered_60s", 0)
            )
            approach_dwell_zones = [
                z for z in ("zone_approach_left", "zone_approach_right") if z in self._zones
            ]
        engagement_rate = round(approach_entered / denom, 3) if denom > 0 else None
        approach_dwells = sorted(
            d
            for zid in approach_dwell_zones
            for _, d in self._zones[zid].completed_dwells
        )
        if approach_dwells:
            mid = len(approach_dwells) // 2
            median_dwell = (
                approach_dwells[mid] if len(approach_dwells) % 2
                else round((approach_dwells[mid - 1] + approach_dwells[mid]) / 2, 2)
            )
        else:
            median_dwell = 0.0
        peak = max((c for _, c in self._concurrency_samples), default=0)
        return {
            "zones": zones_out,
            "line_pass": {"l2r_60s": l2r, "r2l_60s": r2l, "total_60s": l2r + r2l},
            "engagement_rate_60s": engagement_rate,
            "median_dwell_approach_s": median_dwell,
            "peak_concurrent_60s": peak,
        }


import json
from datetime import datetime, timezone


class ZoneMetricsPublisher:
    """Publishes ZoneMetrics.snapshot to IoT topic demo/{thing}/street/zone_metrics."""

    def __init__(self, *, iot, thing: str, role: str, zm: ZoneMetrics, window_secs: int = 60) -> None:
        self._iot = iot
        self._thing = thing
        self._role = role
        self._zm = zm
        self._window_secs = window_secs

    @property
    def topic(self) -> str:
        return f"demo/{self._thing}/{self._role}/zone_metrics"

    def publish_now(self, now: float) -> None:
        snap = self._zm.snapshot(now=now)
        payload = {
            "thing": self._thing,
            "role": self._role,
            "ts": datetime.fromtimestamp(now, tz=timezone.utc).isoformat(),
            "window_secs": self._window_secs,
            **snap,
        }
        self._iot.publish(topic=self.topic, payload=json.dumps(payload), qos=0)
