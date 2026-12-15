"""YOLO11l + ByteTrack wrapper with line-crossing detection.

Inference is delegated to ultralytics YOLO. ByteTrack is the default tracker
in ultralytics. We add a thin LineCrossingZone helper that detects when a
track crosses a configured line (normalized coords, p1→p2).
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Tuple, Dict, List


@dataclass
class LineCrossingZone:
    p1: Tuple[float, float]    # normalized 0..1
    p2: Tuple[float, float]


def _side_of_line(point: Tuple[float, float], p1: Tuple[float, float],
                  p2: Tuple[float, float]) -> float:
    """Returns >0 if point on one side, <0 on the other, 0 on the line."""
    return (p2[0] - p1[0]) * (point[1] - p1[1]) - (p2[1] - p1[1]) * (point[0] - p1[0])


def count_line_crossings(zone: LineCrossingZone, track_history: Dict[int, List[Tuple[float, float]]],
                         frame_w: int, frame_h: int) -> List[dict]:
    """Detects tracks that crossed `zone` between consecutive points."""
    out: List[dict] = []
    for tid, points in track_history.items():
        if len(points) < 2:
            continue
        prev, cur = points[-2], points[-1]
        s_prev = _side_of_line(prev, zone.p1, zone.p2)
        s_cur = _side_of_line(cur, zone.p1, zone.p2)
        if s_prev * s_cur < 0:
            direction = "down" if s_cur > s_prev else "up"
            out.append({"id": tid, "direction": direction})
    return out


# COCO classes we care about for street monitoring:
#   0 person  1 bicycle  2 car  3 motorcycle  5 bus  7 truck
_TRACKED_CLASSES = [0, 1, 2, 3, 5, 7]
_LABEL_BY_CLS = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


class Yolo11ByteTrack:
    """Loads ultralytics YOLO11l + persists ByteTrack history."""

    def __init__(self, model_path: str, conf: float = 0.25) -> None:
        from ultralytics import YOLO    # imported lazily — not available in unit tests
        self.model = YOLO(model_path)
        self.conf = conf
        self._track_history: Dict[int, List[Tuple[float, float]]] = {}

    def infer(self, frame, frame_w: int, frame_h: int) -> dict:
        results = self.model.track(
            frame, persist=True, conf=self.conf, classes=_TRACKED_CLASSES,
            tracker="bytetrack.yaml", verbose=False,
        )[0]
        boxes = []
        if results.boxes is not None and results.boxes.id is not None:
            ids = results.boxes.id.tolist()
            xyxyn = results.boxes.xyxyn.tolist()
            cls_arr = results.boxes.cls.tolist() if results.boxes.cls is not None else [0] * len(ids)
            conf_arr = results.boxes.conf.tolist() if results.boxes.conf is not None else [0.0] * len(ids)
            for box, tid, cls, conf in zip(xyxyn, ids, cls_arr, conf_arr):
                cx = (box[0] + box[2]) / 2
                cy = (box[1] + box[3]) / 2
                tid = int(tid)
                self._track_history.setdefault(tid, []).append((cx, cy))
                self._track_history[tid] = self._track_history[tid][-16:]
                boxes.append({
                    "id": tid,
                    "bbox": box,
                    "centroid": (cx, cy),
                    "label": _LABEL_BY_CLS.get(int(cls), "object"),
                    "confidence": float(conf),
                })
        return {"boxes": boxes, "history": self._track_history, "annotated": results.plot()}
