"""Pure geometry helpers used for wine-bottle movement tracking."""
from wine_select import _center, _distance, _iou, _match_boxes


def test_center_is_bbox_midpoint():
    assert _center([0, 0, 10, 20]) == (5, 10)


def test_distance_euclidean():
    assert _distance((0, 0), (3, 4)) == 5.0


def test_iou_identical_boxes_is_one():
    b = [10, 10, 50, 50]
    assert _iou(b, b) == 1.0


def test_iou_disjoint_boxes_is_zero():
    assert _iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0


def test_iou_partial_overlap():
    # 10x10 boxes overlapping by a 5x10 strip → inter 50, union 150
    got = _iou([0, 0, 10, 10], [5, 0, 15, 10])
    assert abs(got - 50 / 150) < 1e-9


def test_match_boxes_pairs_by_best_iou():
    prev = [[0, 0, 10, 10], [100, 100, 120, 120]]
    curr = [[101, 101, 121, 121], [1, 1, 11, 11]]
    matched = _match_boxes(prev, curr)
    assert (0, 1) in matched
    assert (1, 0) in matched


def test_match_boxes_below_threshold_unmatched():
    prev = [[0, 0, 10, 10]]
    curr = [[9, 9, 30, 30]]  # tiny overlap → IoU < 0.2
    assert _match_boxes(prev, curr) == []


def test_match_boxes_curr_box_used_once():
    # Two prev boxes competing for one curr box — only one may claim it.
    prev = [[0, 0, 10, 10], [1, 1, 11, 11]]
    curr = [[0, 0, 10, 10]]
    matched = _match_boxes(prev, curr)
    assert len(matched) == 1
