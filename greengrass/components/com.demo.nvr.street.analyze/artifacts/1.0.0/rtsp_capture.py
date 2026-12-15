"""Thin wrapper around cv2.VideoCapture with reload() for RTSP URL changes."""
from __future__ import annotations
import logging
from typing import Iterator
import cv2  # type: ignore

log = logging.getLogger(__name__)


class RtspCapture:
    def __init__(self, url: str) -> None:
        self.url = url
        self._cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not self._cap.isOpened():
            log.warning("cap not opened immediately for %s — will retry on first read", url)

    def __iter__(self) -> Iterator:
        while True:
            ok, frame = self._cap.read()
            if not ok:
                log.info("capture EOF/disconnect on %s", self.url)
                # Re-open before ending the iterator. Otherwise a capture that
                # was created while the RTSP source was down (e.g. CCTV not yet
                # publishing) stays dead forever — read() keeps returning False
                # even after the source recovers, because the caller re-iterates
                # the SAME VideoCapture. A fresh handle recovers cleanly.
                self._reopen()
                return
            yield frame

    def _reopen(self) -> None:
        try:
            self._cap.release()
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
        self._cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)

    def reload(self, new_url: str) -> None:
        log.info("reloading capture %s → %s", self.url, new_url)
        try:
            self._cap.release()
        finally:
            self.url = new_url
            self._cap = cv2.VideoCapture(new_url, cv2.CAP_FFMPEG)

    def close(self) -> None:
        self._cap.release()
