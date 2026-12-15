"""IPC subscriber for demo/<thing>/cmd/rtsp_reload.

When a message arrives with role matching this component's role, invoke the
reload callback. The callback is responsible for fetching the new RTSP URL
(SSM lookup) and restarting cv2 + ffmpeg.
"""
from __future__ import annotations
import logging
from typing import Callable

log = logging.getLogger(__name__)


class RtspReloadListener:
    def __init__(self, thing: str, role: str, on_reload: Callable[..., None]) -> None:
        self.thing = thing
        self.role = role
        self.topic = f"demo/{thing}/cmd/rtsp_reload"
        self._on_reload = on_reload

    def _handle_message(self, payload: dict) -> None:
        if payload.get("role") != self.role:
            log.debug("ignoring rtsp_reload for role=%s (we are role=%s)", payload.get("role"), self.role)
            return
        log.info("rtsp_reload request_id=%s", payload.get("request_id"))
        self._on_reload(request_id=payload.get("request_id"))
