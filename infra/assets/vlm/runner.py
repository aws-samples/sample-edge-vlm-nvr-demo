#!/usr/bin/env python3
"""SmolVLM2 inference runner for /test/street/vlm comparison.

One process per EC2. Environment variables (set by systemd unit):
  MODEL_ID    ← "smolvlm2-256m" | "smolvlm2-500m" | "smolvlm2-2b"
  HF_REPO     ← HuggingFace repo id
  RTSP_URL    ← rtsp://<cctv-private-ip>:8554/street
  AWS_REGION  ← ap-northeast-2
  PROMPT_PATH ← /opt/vlm/prompt.txt (default)
  TARGET_FPS  ← "1.0" (default; runner sleeps to maintain this cap)
  MAX_NEW_TOKENS ← "14" (default; counts-only output fits in ≤14 tokens)

Flow:
  1) spawn ffmpeg subprocess piping 1 fps mjpeg to stdout
  2) main thread: read JPEG → SmolVLM2.generate → parser.parse_fast
     → iot-data.publish(result topic) (counts-only schema)
  3) stat thread: every 5s publish latency p50/p95, fps, vram to stat topic
  4) never exits: on errors log + continue (ffmpeg restarted automatically
     by the outer while-True loop in _frame_iter).

self-check mode (--self-check): imports torch + transformers + boto3 and
prints the device. Used by user_data to verify wheels installed correctly
without needing CUDA on the CI builder.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

from parser import parse_fast  # sibling module on PYTHONPATH

LOG = logging.getLogger("vlm-runner")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

RESULT_TOPIC_TMPL = "demo/test/street/vlm/{model_id}/result"
STAT_TOPIC_TMPL = "demo/test/street/vlm/{model_id}/stat"

STAT_INTERVAL_S = 5.0
LATENCY_WINDOW = 30  # keep last 30 samples for p50/p95/fps
FFMPEG_RESPAWN_BACKOFF_S = 2.0
MAX_NEW_TOKENS_DEFAULT = 14


def _env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name, default)
    if v is None or v == "":
        LOG.error("missing required env var %s", name)
        sys.exit(2)
    return v


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "")
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        LOG.warning("invalid %s=%r, using default %s", name, raw, default)
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "")
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        LOG.warning("invalid %s=%r, using default %d", name, raw, default)
        return default


# ── VRAM probe ──────────────────────────────────────────────────────────
def _read_vram_mb() -> tuple[int, int]:
    """Return (used_mb, total_mb) using nvidia-smi. (0, 0) on failure."""
    try:
        out = subprocess.check_output(  # nosec B603 B607 -- build/asset tool; shell=False, fixed nvidia-smi arg list
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            timeout=2,
        ).decode().strip().splitlines()[0]
        used, total = (int(x.strip()) for x in out.split(","))
        return used, total
    except Exception as exc:
        LOG.debug("nvidia-smi probe failed: %s", exc)
        return 0, 0


# ── ffmpeg pipeline ─────────────────────────────────────────────────────
def _spawn_ffmpeg(rtsp_url: str, target_fps: float) -> subprocess.Popen:
    """RTSP → mjpeg stdout. Reconnect handled by caller (Popen died → restart)."""
    cmd = [
        "ffmpeg",
        "-loglevel", "warning",
        "-rtsp_transport", "tcp",
        "-i", rtsp_url,
        "-vf", f"fps={target_fps}",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-",
    ]
    LOG.info("spawn ffmpeg: %s", " ".join(cmd))
    # nosemgrep: dangerous-subprocess-use-audit -- build/asset tool; shell=False; fixed ffmpeg arg list, rtsp_url passed as an -i arg (not a shell string)
    return subprocess.Popen(  # nosec B603 -- build/asset tool; shell=False, fixed ffmpeg arg list
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )


def _read_jpeg_from_stream(stream) -> bytes | None:
    """Read one JPEG (SOI FFD8 ... EOI FFD9) from ffmpeg mjpeg stdout.

    ffmpeg emits back-to-back JPEGs with no length prefix. We scan bytes
    until we see the SOI, then accumulate until EOI. Returns None on EOF
    (ffmpeg died → caller restarts).
    """
    buf = bytearray()
    state = "seek_soi"
    while True:
        chunk = stream.read(4096)
        if not chunk:
            return None
        buf.extend(chunk)
        while True:
            if state == "seek_soi":
                idx = buf.find(b"\xff\xd8")
                if idx < 0:
                    if len(buf) > 8192:
                        buf.clear()
                    break
                del buf[:idx]
                state = "seek_eoi"
            if state == "seek_eoi":
                idx = buf.find(b"\xff\xd9", 2)
                if idx < 0:
                    break
                jpeg = bytes(buf[: idx + 2])
                del buf[: idx + 2]
                return jpeg


def _frame_iter(rtsp_url: str, target_fps: float):
    """Yield JPEG bytes forever. Respawns ffmpeg on any failure."""
    while True:
        proc = None
        try:
            proc = _spawn_ffmpeg(rtsp_url, target_fps)
            while True:
                jpeg = _read_jpeg_from_stream(proc.stdout)
                if jpeg is None:
                    LOG.warning("ffmpeg stdout EOF; respawning in %ss", FFMPEG_RESPAWN_BACKOFF_S)
                    break
                yield jpeg
        except Exception:
            LOG.exception("frame iter error; respawning in %ss", FFMPEG_RESPAWN_BACKOFF_S)
        finally:
            if proc and proc.poll() is None:
                proc.kill()
            time.sleep(FFMPEG_RESPAWN_BACKOFF_S)


# ── Model wrapper ───────────────────────────────────────────────────────
class SmolVlmRunner:
    def __init__(self, hf_repo: str):
        import torch
        # SmolVLM2 needs AutoModelForImageTextToText on transformers >=4.50;
        # fall back to AutoModelForVision2Seq (old alias) on older installs
        # so the runner tolerates both pinned deps and re-provisioned EC2s.
        try:
            from transformers import AutoModelForImageTextToText as _AutoModel
        except ImportError:
            from transformers import AutoModelForVision2Seq as _AutoModel
        from transformers import AutoProcessor
        from PIL import Image  # noqa: F401 — used by _infer

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.dtype = torch.float16 if self.device == "cuda" else torch.float32
        LOG.info("loading %s on %s (%s)", hf_repo, self.device, self.dtype)
        self.processor = AutoProcessor.from_pretrained(hf_repo)
        # Disable image splitting — SmolVLM2 processor defaults to 13 tiles
        # which pushes prefill to 1.5s+ on 2.2B (measured 2026-05-07). A single
        # tile costs ~86% less prefill with no counting-quality loss on the
        # street demo feed (see spec §1). We check for the attribute
        # first because older transformers releases may not expose it.
        img_proc = getattr(self.processor, "image_processor", None)
        if img_proc is not None and hasattr(img_proc, "do_image_splitting"):
            img_proc.do_image_splitting = False
        else:
            LOG.warning(
                "image_processor has no do_image_splitting attribute; "
                "prefill may be slow — transformers API changed?"
            )
        self.model = _AutoModel.from_pretrained(
            hf_repo,
            torch_dtype=self.dtype,
        ).to(self.device)
        self.model.eval()
        LOG.info("model ready")

    def infer(self, jpeg_bytes: bytes, prompt: str, max_new_tokens: int) -> str:
        """Return decoded assistant text."""
        from PIL import Image

        img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image"},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        input_text = self.processor.apply_chat_template(
            messages, add_generation_prompt=True
        )
        inputs = self.processor(
            text=input_text,
            images=[img],
            return_tensors="pt",
        ).to(self.device)
        # Cast pixel tensors to the model dtype (fp16 on CUDA). Token ids
        # must stay int64, so cast selectively on floating-point tensors.
        for key, val in list(inputs.items()):
            if hasattr(val, "dtype") and val.dtype in (self.torch.float32, self.torch.float64):
                inputs[key] = val.to(self.dtype)
        with self.torch.no_grad():
            out = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
            )
        # Trim the prompt tokens so we only decode the assistant reply
        input_len = inputs["input_ids"].shape[1]
        new_tokens = out[0, input_len:]
        text = self.processor.decode(new_tokens, skip_special_tokens=True)
        return text


# ── IoT publisher ───────────────────────────────────────────────────────
class IotPublisher:
    def __init__(self, region: str):
        import boto3

        self.client = boto3.client("iot-data", region_name=region)

    def publish(self, topic: str, payload: dict) -> None:
        try:
            self.client.publish(
                topic=topic,
                qos=0,
                payload=json.dumps(payload, ensure_ascii=False).encode(),
            )
        except Exception:
            LOG.exception("iot publish failed on %s", topic)


# ── Stat thread ─────────────────────────────────────────────────────────
def _stat_loop(
    publisher: IotPublisher,
    model_id: str,
    latencies: collections.deque,
    started_at: float,
    stop_event: threading.Event,
):
    topic = STAT_TOPIC_TMPL.format(model_id=model_id)
    while not stop_event.is_set():
        stop_event.wait(STAT_INTERVAL_S)
        if stop_event.is_set():
            return
        snap = list(latencies)
        if snap:
            sorted_ms = sorted(snap)
            p50 = sorted_ms[len(sorted_ms) // 2]
            p95 = sorted_ms[min(len(sorted_ms) - 1,
                                int(len(sorted_ms) * 0.95))]
            # fps_last_30s: inference throughput (len / sum-of-latencies),
            # i.e. what wall-clock fps we'd sustain at 100% duty. For a
            # target_fps=1 idle period this UNDERSTATES actual fps.
            fps = min(30.0, len(snap) / max(1e-3, sum(snap) / 1000.0))
        else:
            p50 = p95 = 0
            fps = 0.0
        vram_used, vram_total = _read_vram_mb()
        publisher.publish(topic, {
            "model_id": model_id,
            "ts": _now_iso(),
            "latency_ms_p50": int(p50),
            "latency_ms_p95": int(p95),
            "fps_last_30s": round(fps, 2),
            "vram_used_mb": vram_used,
            "vram_total_mb": vram_total,
            "uptime_s": int(time.time() - started_at),
        })


# ── Main ────────────────────────────────────────────────────────────────
def _run() -> int:
    model_id = _env("MODEL_ID")
    hf_repo = _env("HF_REPO")
    rtsp_url = _env("RTSP_URL")
    region = _env("AWS_REGION", "ap-northeast-2")
    prompt_path = _env("PROMPT_PATH", "/opt/vlm/prompt.txt")
    target_fps = _env_float("TARGET_FPS", 1.0)
    max_new_tokens = _env_int("MAX_NEW_TOKENS", MAX_NEW_TOKENS_DEFAULT)

    with open(prompt_path, "r", encoding="utf-8") as fh:
        prompt = fh.read().strip()

    runner = SmolVlmRunner(hf_repo)
    publisher = IotPublisher(region)
    result_topic = RESULT_TOPIC_TMPL.format(model_id=model_id)

    latencies: collections.deque = collections.deque(maxlen=LATENCY_WINDOW)
    started_at = time.time()
    stop = threading.Event()
    stat_th = threading.Thread(
        target=_stat_loop,
        args=(publisher, model_id, latencies, started_at, stop),
        daemon=True,
        name="stat",
    )
    stat_th.start()

    period = 1.0 / target_fps
    last_publish = 0.0
    try:
        # Note: when inference is slower than period (rare with max_new=14),
        # each JPEG we yield from _frame_iter came from the ffmpeg pipe buffer
        # and is therefore up to (inference_ms - period) ms stale. Acceptable
        # for a 1 fps street cam.
        for jpeg in _frame_iter(rtsp_url, target_fps):
            # Respect target_fps even if ffmpeg delivers faster during recovery
            now = time.monotonic()
            if now - last_publish < period:
                continue
            captured_at = _now_iso()
            t0 = time.monotonic()
            try:
                raw_text = runner.infer(jpeg, prompt, max_new_tokens)
            except Exception:
                LOG.exception("infer failed; skipping frame")
                continue
            inference_ms = int((time.monotonic() - t0) * 1000)
            latencies.append(inference_ms)
            last_publish = now

            parsed = parse_fast(raw_text)
            payload = {
                "model_id": model_id,
                "captured_at": captured_at,
                "inference_ms": inference_ms,
                **parsed,
            }
            publisher.publish(result_topic, payload)
            if parsed.get("error"):
                LOG.warning("%s parse_err ms=%d raw=%r",
                            model_id, inference_ms, raw_text[:300])
            else:
                LOG.info("%s p=%s v=%s ms=%d",
                         model_id, parsed["persons"], parsed["vehicles"],
                         inference_ms)
    finally:
        stop.set()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-check", action="store_true",
                    help="Only verify imports + report device")
    args = ap.parse_args()

    if args.self_check:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        import boto3  # noqa: F401
        from PIL import Image  # noqa: F401
        print(f"torch={torch.__version__} cuda={torch.cuda.is_available()}")
        return 0
    return _run()


if __name__ == "__main__":
    sys.exit(main())
