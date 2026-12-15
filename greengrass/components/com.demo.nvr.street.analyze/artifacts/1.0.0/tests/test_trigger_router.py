from trigger_router import TriggerRouter


def test_zone_dwell_triggers_after_threshold_seconds():
    r = TriggerRouter(zone_dwell_secs=10, line_burst_count=5)
    # tick=0..9 same track in zone — no trigger
    for t in range(10):
        result = r.feed(now=float(t), tracks_in_zone=[{"id": 1}], line_crossings=[])
        if t < 10:
            assert result is None
    # tick=10: dwell ≥10s → trigger
    result = r.feed(now=10.0, tracks_in_zone=[{"id": 1}], line_crossings=[])
    assert result is not None
    assert result.kind == "zone_dwell"


def test_line_burst_triggers_when_count_reached():
    r = TriggerRouter(zone_dwell_secs=10, line_burst_count=3)
    for i in range(2):
        result = r.feed(now=float(i), tracks_in_zone=[], line_crossings=[{"id": i}])
        assert result is None
    result = r.feed(now=2.0, tracks_in_zone=[], line_crossings=[{"id": 99}])
    assert result is None    # only 1 crossing in this feed
    # but a single feed with 3 crossings DOES trigger
    r2 = TriggerRouter(zone_dwell_secs=10, line_burst_count=3)
    result2 = r2.feed(now=0.0, tracks_in_zone=[], line_crossings=[{"id": 1}, {"id": 2}, {"id": 3}])
    assert result2 is not None
    assert result2.kind == "line_burst"


def test_manual_cmd_always_triggers():
    r = TriggerRouter(zone_dwell_secs=10, line_burst_count=5)
    result = r.manual(now=1.0, request_id="abc")
    assert result is not None
    assert result.kind == "manual"
    assert result.request_id == "abc"


def test_zone_dwell_resets_when_track_leaves():
    r = TriggerRouter(zone_dwell_secs=10, line_burst_count=5)
    r.feed(now=0.0, tracks_in_zone=[{"id": 1}], line_crossings=[])
    r.feed(now=5.0, tracks_in_zone=[{"id": 1}], line_crossings=[])
    r.feed(now=6.0, tracks_in_zone=[], line_crossings=[])    # left
    result = r.feed(now=12.0, tracks_in_zone=[{"id": 1}], line_crossings=[])
    assert result is None    # only 0s of new dwell
