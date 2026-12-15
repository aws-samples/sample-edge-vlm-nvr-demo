from yolo_tracker import LineCrossingZone, count_line_crossings


def test_line_crossing_detected_when_track_crosses_line():
    line = LineCrossingZone(p1=(0.0, 0.5), p2=(1.0, 0.5))
    track_history = {1: [(0.5, 0.4), (0.5, 0.6)]}    # crossed top-to-bottom
    crossings = count_line_crossings(line, track_history, frame_w=1280, frame_h=720)
    assert len(crossings) == 1
    assert crossings[0]["id"] == 1
    assert crossings[0]["direction"] == "down"


def test_no_crossing_when_track_stays_on_one_side():
    line = LineCrossingZone(p1=(0.0, 0.5), p2=(1.0, 0.5))
    track_history = {1: [(0.5, 0.3), (0.5, 0.4)]}
    assert count_line_crossings(line, track_history, frame_w=1280, frame_h=720) == []
