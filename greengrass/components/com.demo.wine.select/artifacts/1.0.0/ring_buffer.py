"""In-RAM ring buffer of fragmented MP4 chunks indexed by capture timestamp.

The fragmented MP4 stream from ffmpeg has its `moov` atom only in the first
emitted chunk (the init segment). The deque drops it after `max_chunks`,
so a `slice_window()` that excludes the init returns moof/mdat fragments
without a container header — Pegasus then rejects the clip with
"Unprocessable video, please check the video codec or duration".

Mp4RingBuffer keeps the very first push as a separate `init_segment` slot
and `concat()` prepends it whenever the slice doesn't already include it.

Shared with com.demo.nvr.street.analyze (vendored copy).
"""
from __future__ import annotations
import threading
from collections import deque
from typing import List, Tuple


class Mp4RingBuffer:
    def __init__(self, max_chunks: int = 12) -> None:
        self._chunks: deque[Tuple[float, bytes]] = deque(maxlen=max_chunks)
        self._init_segment: bytes | None = None
        self._lock = threading.Lock()

    def push(self, chunk: bytes, ts: float) -> None:
        with self._lock:
            if self._init_segment is None:
                # First chunk carries the moov atom — keep it pinned.
                self._init_segment = chunk
            self._chunks.append((ts, chunk))

    def slice_window(self, start_ts: float, end_ts: float) -> List[bytes]:
        with self._lock:
            return [c for ts, c in self._chunks if start_ts <= ts <= end_ts]

    def concat(self, chunks: List[bytes]) -> bytes:
        with self._lock:
            init = self._init_segment
        if init is None or not chunks:
            return b"".join(chunks)
        # If the slice already starts with the init segment (only when the
        # ring hasn't rolled past chunk 0 yet), don't double-prepend.
        if chunks and chunks[0] is init:
            return b"".join(chunks)
        return init + b"".join(chunks)
