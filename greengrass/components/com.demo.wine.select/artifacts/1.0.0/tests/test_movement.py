"""_check_movement state machine — streak counting, cooldown suppression,
and event scheduling. Uses __new__ to skip the heavy __init__ (YOLO/boto3);
only the attributes the state machine reads are set.
"""
import time

from wine_select import WineSelectAnalyzer


def _analyzer(move_threshold_px=30.0, consec_move_frames=2):
    a = WineSelectAnalyzer.__new__(WineSelectAnalyzer)
    a.move_threshold_px = move_threshold_px
    a.consec_move_frames = consec_move_frames
    a._prev_boxes = []
    a._move_streak = 0
    a._cooldown_until = 0.0
    a._engagement = None
    a._motion_pending = False
    a._scheduled = []
    a._schedule_event = lambda detected_at, details, boxes: a._scheduled.append(
        (detected_at, details, boxes)
    )
    return a


def _shift(box, dx, dy=0):
    x1, y1, x2, y2 = box
    return [x1 + dx, y1 + dy, x2 + dx, y2 + dy]


BOX = [100, 100, 200, 300]


def test_first_frame_only_seeds_prev_boxes():
    a = _analyzer()
    a._check_movement([BOX], "t0")
    assert a._prev_boxes == [BOX]
    assert a._move_streak == 0
    assert a._scheduled == []


def test_small_move_below_threshold_resets_streak():
    a = _analyzer(move_threshold_px=30.0)
    a._check_movement([BOX], "t0")
    a._check_movement([_shift(BOX, 5)], "t1")   # 5px < 30px
    assert a._move_streak == 0
    assert a._scheduled == []


def test_event_fires_after_consecutive_moves():
    a = _analyzer(move_threshold_px=30.0, consec_move_frames=2)
    b0 = BOX
    b1 = _shift(b0, 40)
    b2 = _shift(b1, 40)
    a._check_movement([b0], "t0")
    a._check_movement([b1], "t1")   # streak 1
    assert a._scheduled == []
    a._check_movement([b2], "t2")   # streak 2 → schedule + streak reset
    assert len(a._scheduled) == 1
    assert a._move_streak == 0
    detected_at, details, boxes = a._scheduled[0]
    assert detected_at == "t2"
    assert details[0]["distance_px"] >= 30.0
    assert boxes == [b2]


def test_cooldown_suppresses_movement_detection():
    a = _analyzer()
    a._cooldown_until = time.monotonic() + 60
    a._check_movement([BOX], "t0")
    a._check_movement([_shift(BOX, 100)], "t1")
    assert a._scheduled == []
    assert a._move_streak == 0
    # prev_boxes still tracks so detection resumes cleanly post-cooldown
    assert a._prev_boxes == [_shift(BOX, 100)]


def test_empty_frame_resets_streak():
    a = _analyzer(consec_move_frames=2)
    a._check_movement([BOX], "t0")
    a._check_movement([_shift(BOX, 40)], "t1")  # streak 1
    a._check_movement([], "t2")                 # bottle occluded → reset
    assert a._move_streak == 0
    a._check_movement([BOX], "t3")
    a._check_movement([_shift(BOX, 40)], "t4")  # streak 1 again — no event yet
    assert a._scheduled == []


def test_motion_sets_engagement_pending_flag():
    a = _analyzer(consec_move_frames=99)  # never schedule; flag only
    a._engagement = object()              # any non-None sentinel
    a._check_movement([BOX], "t0")
    a._check_movement([_shift(BOX, 50)], "t1")
    assert a._motion_pending is True
