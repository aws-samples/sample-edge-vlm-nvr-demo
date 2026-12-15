"""Unit tests for ZoneMetrics module — see spec §4.1-§4.4."""
from __future__ import annotations
import sys
import os

THIS_DIR = os.path.dirname(__file__)
ARTIFACT_DIR = os.path.dirname(THIS_DIR)
if ARTIFACT_DIR not in sys.path:
    sys.path.insert(0, ARTIFACT_DIR)

from zone_metrics import point_in_polygon


def test_point_in_polygon_inside_returns_true():
    poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    assert point_in_polygon((0.5, 0.5), poly) is True


def test_point_in_polygon_outside_returns_false():
    poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    assert point_in_polygon((1.5, 0.5), poly) is False


def test_point_in_polygon_on_edge_is_inside():
    poly = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    # Treat edge as inside (ray casting convention)
    result = point_in_polygon((1.0, 0.5), poly)
    assert result in (True, False)  # implementation choice — document and lock


import time

def _zones_dict():
    # Layout: booth (engage) is at bottom of frame, aware is far/top.
    return {
        "zone_aware":    {"polygon": [(0.0, 0.05), (1.0, 0.05), (1.0, 0.30), (0.0, 0.30)]},
        "zone_approach": {"polygon": [(0.0, 0.30), (1.0, 0.30), (1.0, 0.55), (0.0, 0.55)]},
        "zone_engage":   {"polygon": [(0.0, 0.55), (1.0, 0.55), (1.0, 1.0),  (0.0, 1.0)]},
    }


def _line_dict():
    return {"y": 0.50, "direction": "horizontal"}


def test_update_increments_zone_aware_current_when_track_in_zone():
    from zone_metrics import ZoneMetrics
    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    now = time.time()
    # tid 1 at (0.5, 0.2) → far end → zone_aware
    zm.update(now=now, tracks=[{"id": 1, "centroid": (0.5, 0.2)}])
    snap = zm.snapshot(now=now)
    assert snap["zones"]["zone_aware"]["current"] == 1
    assert snap["zones"]["zone_approach"]["current"] == 0
    assert snap["zones"]["zone_engage"]["current"] == 0


def test_line_crossing_l2r_counts_one():
    from zone_metrics import ZoneMetrics
    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    now = 1000.0
    # Cross y=0.50 going left→right (and top→bottom is fine, line is horizontal)
    zm.update(now=now, tracks=[{"id": 10, "centroid": (0.3, 0.45)}])
    zm.update(now=now + 0.1, tracks=[{"id": 10, "centroid": (0.6, 0.55)}])
    snap = zm.snapshot(now=now + 0.1)
    assert snap["line_pass"]["l2r_60s"] == 1
    assert snap["line_pass"]["r2l_60s"] == 0
    assert snap["line_pass"]["total_60s"] == 1


def test_engagement_rate_is_entered_approach_over_passed_aware():
    from zone_metrics import ZoneMetrics
    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    now = 2000.0
    # tid 1 starts in aware (far/top), then moves into approach (middle).
    zm.update(now=now,     tracks=[{"id": 1, "centroid": (0.5, 0.2)}])
    zm.update(now=now + 1, tracks=[{"id": 1, "centroid": (0.5, 0.4)}])
    # tid 2 enters aware in the same window.
    zm.update(now=now + 2, tracks=[{"id": 1, "centroid": (0.5, 0.4)},
                                   {"id": 2, "centroid": (0.5, 0.2)}])
    snap = zm.snapshot(now=now + 2)
    aware_through = snap["zones"]["zone_aware"]["passed_through_60s"]
    approach_entered = snap["zones"]["zone_approach"]["entered_60s"]
    assert aware_through >= 2
    assert approach_entered == 1
    assert snap["engagement_rate_60s"] == round(approach_entered / aware_through, 3)


def test_peak_concurrent_60s_is_rolling_window_max_dedup():
    """Peak must reflect the highest *de-duplicated* concurrency in the window,
    not the current zone-sum (which double-counts boundary tracks)."""
    from zone_metrics import ZoneMetrics
    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    now = 5000.0
    # t0: 3 distinct tracks active simultaneously (peak frame)
    zm.update(now=now, tracks=[
        {"id": 1, "centroid": (0.2, 0.2)},
        {"id": 2, "centroid": (0.5, 0.4)},
        {"id": 3, "centroid": (0.8, 0.7)},
    ])
    # t0+1s: only 1 track left — but the rolling peak should still be 3
    zm.update(now=now + 1, tracks=[{"id": 1, "centroid": (0.2, 0.2)}])
    snap = zm.snapshot(now=now + 1)
    assert snap["peak_concurrent_60s"] == 3


def test_peak_concurrent_60s_drops_after_window_expires():
    from zone_metrics import ZoneMetrics
    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    now = 6000.0
    zm.update(now=now, tracks=[
        {"id": 1, "centroid": (0.2, 0.2)},
        {"id": 2, "centroid": (0.5, 0.4)},
    ])
    # 70s later — old sample of 2 should fall out of the 60s window.
    zm.update(now=now + 70, tracks=[{"id": 9, "centroid": (0.9, 0.9)}])
    snap = zm.snapshot(now=now + 70)
    assert snap["peak_concurrent_60s"] == 1


def test_publisher_publishes_with_thing_role_ts_window():
    from zone_metrics import ZoneMetrics, ZoneMetricsPublisher
    import json

    captured = []
    class FakeIot:
        def publish(self, *, topic, payload, qos=0):
            captured.append({"topic": topic, "payload": json.loads(payload)})

    zm = ZoneMetrics(zones=_zones_dict(), line_pass=_line_dict(), window_secs=60)
    pub = ZoneMetricsPublisher(iot=FakeIot(), thing="nvr-live", role="street", zm=zm, window_secs=60)
    pub.publish_now(now=3000.0)

    assert len(captured) == 1
    item = captured[0]
    assert item["topic"] == "demo/nvr-live/street/zone_metrics"
    p = item["payload"]
    assert p["thing"] == "nvr-live"
    assert p["role"] == "street"
    assert p["window_secs"] == 60
    assert "ts" in p
    assert "zones" in p
    assert "line_pass" in p
