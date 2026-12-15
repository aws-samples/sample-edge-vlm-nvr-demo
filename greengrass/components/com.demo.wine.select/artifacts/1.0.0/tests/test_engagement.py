"""EngagementState — 5s motion window + idle-streak cycle termination."""
from wine_select import EngagementState


def test_snapshot_empty_window():
    eng = EngagementState(window_secs=5, idle_threshold_ticks=5)
    snap = eng.snapshot()
    assert snap == {"moved_in_last_1s": False, "total_moves_in_window": 0}


def test_tick_accumulates_moves_in_window():
    eng = EngagementState(window_secs=5, idle_threshold_ticks=5)
    for moved in (True, False, True):
        eng.tick(moved)
    snap = eng.snapshot()
    assert snap["total_moves_in_window"] == 2
    assert snap["moved_in_last_1s"] is True


def test_window_slides_and_drops_old_ticks():
    eng = EngagementState(window_secs=3, idle_threshold_ticks=5)
    eng.tick(True)
    for _ in range(3):  # pushes the initial True out of the 3-slot window
        eng.tick(False)
    assert eng.snapshot()["total_moves_in_window"] == 0


def test_is_still_engaged_threshold():
    eng = EngagementState(window_secs=5, idle_threshold_ticks=5)
    eng.tick(True)
    assert not eng.is_still_engaged(threshold=2)
    eng.tick(True)
    assert eng.is_still_engaged(threshold=2)


def test_idle_streak_resets_on_motion():
    eng = EngagementState(window_secs=5, idle_threshold_ticks=3)
    eng.tick(False)
    eng.tick(False)
    eng.tick(True)   # reset
    eng.tick(False)
    assert not eng.should_end_cycle()


def test_should_end_cycle_after_idle_threshold():
    eng = EngagementState(window_secs=5, idle_threshold_ticks=3)
    for _ in range(3):
        eng.tick(False)
    assert eng.should_end_cycle()
