"""vlm_shared.media — 영상 정규화 (Pegasus 입력용).

street_narrator/kvs_client.py + booth_wine_agent/kvs_client.py에 중복되어 있던
remux_mkv_to_mp4를 추출(SECURITY-10 중복 제거). 동작 동일.

C-01: /tmp만 사용, finally에서 즉시 정리. 영구 저장 없음.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile

logger = logging.getLogger(__name__)


def remux_to_mp4(raw_bytes: bytes, duration_seconds: int = 5) -> bytes:
    """Edge fragmented MP4(또는 MKV) → Pegasus-acceptable H.264 MP4 재인코딩.

    Edge가 ring buffer에서 잘라 보내는 fragmented MP4는 PTS/DTS 단절·GOP 경계
    부정확·가변 fps로 단순 transmux(-c copy)는 Pegasus 1.2가 거부한다. 검증된
    재인코딩 파라미터:
      -fflags +genpts / -vf fps=15 / -c:v libx264 ultrafast yuv420p /
      -movflags +faststart / -an
    Pegasus 제약: duration 4–60s, ≤1080p, H.264.
    """
    ffmpeg_bin = os.environ.get("FFMPEG_BIN", "ffmpeg")
    # C-01: unique files under the system temp dir (Lambda: /tmp), created
    # atomically via mkstemp so the names are unpredictable (no symlink/TOCTOU
    # race) and always removed in the finally block. No hardcoded /tmp literal.
    in_fd, in_path = tempfile.mkstemp(prefix="kvs_in_", suffix=".mp4")
    out_fd, out_path = tempfile.mkstemp(prefix="kvs_out_", suffix=".mp4")
    os.close(out_fd)  # ffmpeg (re)creates this; we only reserved the name
    try:
        with os.fdopen(in_fd, "wb") as f:
            f.write(raw_bytes)
        # nosemgrep: dangerous-subprocess-use-audit,dangerous-subprocess-use-tainted-env-args -- shell=False; fixed arg list; only FFMPEG_BIN (deploy env) + generated temp paths, no user shell string
        proc = subprocess.run(  # nosec B603
            [  # nosemgrep -- shell=False; fixed arg list; only FFMPEG_BIN (deploy env) + generated temp paths, no user shell string
                ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
                "-fflags", "+genpts",
                "-i", in_path,
                "-vf", "fps=15",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                "-an",
                out_path,
            ],
            capture_output=True,
            timeout=30,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"ffmpeg normalize failed (rc={proc.returncode}): "
                f"{proc.stderr.decode()[:300]}"
            )
        try:
            # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed arg list (ffmpeg probe of a generated temp file)
            probe = subprocess.run(  # nosec B603
                [ffmpeg_bin, "-i", out_path],  # nosemgrep -- shell=False; fixed arg list (ffmpeg probe of a generated temp file)
                capture_output=True, timeout=10,
            )
            stderr = (probe.stderr or b"").decode("utf-8", "replace")
            for line in stderr.splitlines():
                if "Duration:" in line or "Stream #" in line:
                    logger.info("normalize probe: %s", line.strip())
        except Exception as e:
            logger.warning("probe failed: %s", e)
        with open(out_path, "rb") as f:
            return f.read()
    finally:
        for path in (in_path, out_path):
            if os.path.exists(path):
                os.unlink(path)


# 하위호환 alias (기존 호출부가 remux_mkv_to_mp4를 import해 왔음)
remux_mkv_to_mp4 = remux_to_mp4
