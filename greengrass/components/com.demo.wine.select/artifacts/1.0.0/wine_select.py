#!/usr/bin/env python3
"""
com.demo.wine.select

RTSP → GStreamer tee:
  Branch A: H264 passthrough → kvssink (KVS 스트리밍)
  Branch B: 2fps JPEG decode → YOLO11l 와인 위치 이동 감지

와인 감지 로직:
  - wine 클래스 바운딩박스 중심점(IoU 기반) 추적
  - 중심점이 MoveThresholdPx 이상 이동 시 "이동 감지" 판정
  - 이동 감지 후 EventDelaySecs 초 경과 시 IoT Core event 발행
  - event: demo/{thing}/booth/event → booth_wine_agent Lambda 트리거 (Direct Invoke)
"""
import argparse
import base64
import collections
import json
import logging
import math
import os
import queue
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback

# Resolve ffmpeg binary once at import time. ggc_user PATH may not include
# /opt/bin (where the kvssink-bundled ffmpeg lives), so we probe PATH first
# and fall back to the well-known kvssink layer location. This avoids a
# silent FileNotFoundError when _Mp4FragProducer spawns its child.
_FFMPEG_BIN = shutil.which("ffmpeg") or "/opt/bin/ffmpeg"

import cv2
import numpy as np
from PIL import Image
from ultralytics import YOLO

import boto3
from awsiot.greengrasscoreipc.clientv2 import GreengrassCoreIPCClientV2

from ring_buffer import Mp4RingBuffer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# Lambda invoke target (Edge → Lambda direct, replaces IoT Rule trigger)
# ──────────────────────────────────────────────

# Edge-redesign: per-env Lambdas collapsed into a single
# unified function. The old {env} template is gone; the env still rides the
# payload so the Lambda routes the right DDB partition.
LAMBDA_FUNCTION_NAME = os.environ.get(
    "BOOTH_WINE_AGENT_FUNCTION", "demo-booth-wine-agent",
)
WINE_ENV = os.environ.get("WINE_ENV", "test")  # set via recipe per instance


def _make_lambda_client(region: str):
    import boto3
    from botocore.config import Config
    cfg = Config(region_name=region, read_timeout=30, connect_timeout=5,
                 retries={"max_attempts": 0})
    return boto3.client("lambda", config=cfg)


def _isoformat_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _isoformat_offset(iso: str, delta_seconds: int) -> str:
    from datetime import datetime, timedelta, timezone
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    out = dt + timedelta(seconds=delta_seconds)
    return out.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _remux_for_pegasus(raw_mp4: bytes) -> bytes | None:
    """Concatenated fragmented-MP4 chunks aren't always a valid container —
    Pegasus rejected them with 'Unprocessable video, please check the video
    codec or duration'. Pipe through ffmpeg with `-c copy -movflags faststart`
    so we get a single moov-at-front MP4. RAM-only (stdin/stdout pipes), no
    disk write — keeps C-01 Zero Persistence intact.
    """
    if not raw_mp4:
        return None
    import subprocess
    try:
        # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed ffmpeg arg list; RAM pipes only
        proc = subprocess.run(  # nosec B603
            [_FFMPEG_BIN, "-loglevel", "error",
             "-f", "mp4", "-i", "pipe:0",
             "-c", "copy",
             "-movflags", "faststart+empty_moov",
             "-f", "mp4", "pipe:1"],
            input=raw_mp4, capture_output=True, check=False, timeout=15,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
        log.warning("remux failed rc=%d stderr=%s",
                    proc.returncode, proc.stderr[:200] if proc.stderr else b"")
    except Exception:
        log.exception("remux exception")
    return None


# ──────────────────────────────────────────────
# IoT Core 발행
# ──────────────────────────────────────────────

def _get_iot_data_client(region: str):
    # Pin retries=0. The default legacy retry mode burns through 5
    # half-open sockets per failed publish; left unbounded it climbs ulimit
    # in ~hours and triggers OSError 24 (Too many open files), wedging
    # both publish and webrtc reconnect.
    from botocore.config import Config
    iot = boto3.client("iot", region_name=region)
    endpoint = iot.describe_endpoint(endpointType="iot:Data-ATS")["endpointAddress"]
    cfg = Config(region_name=region, read_timeout=10, connect_timeout=5,
                 retries={"max_attempts": 0})
    return boto3.client(
        "iot-data",
        endpoint_url=f"https://{endpoint}",
        config=cfg,
    )


def _publish_iot(client, topic: str, payload: dict):
    try:
        client.publish(
            topic=topic,
            qos=0,
            payload=json.dumps(payload),
        )
        log.info("IoT published topic=%s payload=%s", topic, json.dumps(payload)[:120])
    except Exception:
        log.error("IoT publish failed:\n%s", traceback.format_exc())


# ──────────────────────────────────────────────
# 와인 박스 위치 추적 헬퍼
# ──────────────────────────────────────────────

def _center(bbox: list) -> tuple:
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _distance(a: tuple, b: tuple) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _iou(b1: list, b2: list) -> float:
    ix1 = max(b1[0], b2[0])
    iy1 = max(b1[1], b2[1])
    ix2 = min(b1[2], b2[2])
    iy2 = min(b1[3], b2[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter == 0:
        return 0.0
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    return inter / (a1 + a2 - inter)


def _match_boxes(prev: list, curr: list, iou_thresh: float = 0.2) -> list:
    """prev 박스 리스트와 curr 박스 리스트를 IoU로 매칭. [(prev_idx, curr_idx), ...]"""
    matched = []
    used_curr = set()
    for pi, pb in enumerate(prev):
        best_iou, best_ci = 0.0, -1
        for ci, cb in enumerate(curr):
            if ci in used_curr:
                continue
            iou = _iou(pb, cb)
            if iou > best_iou:
                best_iou, best_ci = iou, ci
        if best_ci >= 0 and best_iou >= iou_thresh:
            matched.append((pi, best_ci))
            used_curr.add(best_ci)
    return matched


# ──────────────────────────────────────────────
# RTSP 캡처 + KVS 스트리밍
# KVS: 별도 subprocess로 ffmpeg → kvssink GStreamer 파이프라인 실행
#      (YOLO CUDA context와 분리)
# 추론: OpenCV VideoCapture로 프레임 수신 → frames_queue
# ──────────────────────────────────────────────

KVS_GST_SCRIPT = """
import sys, os, json, signal, urllib.request
import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst, GLib

rtsp_url    = sys.argv[1]
stream_name = sys.argv[2]
region      = sys.argv[3]

# kvssink는 AWS_ACCESS_KEY_ID 등 환경변수에서 자격증명을 읽음
# EC2 IMDS v2에서 직접 획득 (kvs_frame_producer.py와 동일한 방식)
try:
    token_req = urllib.request.Request(
        "http://169.254.169.254/latest/api/token",
        method="PUT",
        headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
    )
    token = urllib.request.urlopen(token_req, timeout=3).read().decode()
    role_req = urllib.request.Request(
        "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
        headers={"X-aws-ec2-metadata-token": token},
    )
    role = urllib.request.urlopen(role_req, timeout=3).read().decode().strip()
    creds_req = urllib.request.Request(
        f"http://169.254.169.254/latest/meta-data/iam/security-credentials/{role}",
        headers={"X-aws-ec2-metadata-token": token},
    )
    creds = json.loads(urllib.request.urlopen(creds_req, timeout=3).read())
    os.environ["AWS_ACCESS_KEY_ID"]     = creds["AccessKeyId"]
    os.environ["AWS_SECRET_ACCESS_KEY"] = creds["SecretAccessKey"]
    os.environ["AWS_SESSION_TOKEN"]     = creds["Token"]
    print(f"IMDS credentials loaded (role={role})", flush=True)
except Exception as e:
    print(f"IMDS creds failed: {e}", flush=True)

Gst.init(None)
pipeline_desc = (
    f"rtspsrc location={rtsp_url} "
    f"short-header=TRUE protocols=tcp latency=200 do-retransmission=false "
    f"! rtph264depay ! h264parse "
    f"! video/x-h264,stream-format=avc,alignment=au "
    f"! kvssink stream-name={stream_name} "
    f"  storage-size=128 fragment-duration=500 avg-bandwidth-bps=4194304 "
    f"  aws-region={region}"
)
print(f"Starting pipeline: stream={stream_name}", flush=True)
pipeline = Gst.parse_launch(pipeline_desc)
bus = pipeline.get_bus()
bus.add_signal_watch()
loop = GLib.MainLoop()

def on_message(bus, msg):
    if msg.type == Gst.MessageType.ERROR:
        err, dbg = msg.parse_error()
        print(f"GStreamer ERROR: {err} | {dbg}", flush=True)
        loop.quit()
    elif msg.type == Gst.MessageType.EOS:
        print("EOS", flush=True)
        loop.quit()

bus.connect("message", on_message)
signal.signal(signal.SIGTERM, lambda s, f: loop.quit())
pipeline.set_state(Gst.State.PLAYING)
print("Pipeline PLAYING", flush=True)
loop.run()
pipeline.set_state(Gst.State.NULL)
print("Pipeline stopped", flush=True)
"""


class _Mp4FragProducer:
    """Spawn ffmpeg as a child reading RTSP → emitting fragmented MP4 frags
    on stdout (1 s per frag, 3 Mbps). Parent thread reads stdout in 1 s
    chunks and pushes into the ring buffer.

    Why a separate ffmpeg from the KVS branch:
      The KVS branch is GStreamer (kvssink). We do not multiplex ringbuffer
      output through it — keeping the ringbuffer as a sibling subprocess is
      simpler, and isolates failures.
    """
    def __init__(self, rtsp_url: str, ringbuffer: Mp4RingBuffer,
                 stop_event: threading.Event, target_bitrate_kbps: int = 3000):
        self.rtsp_url = rtsp_url
        self.rb = ringbuffer
        self.stop = stop_event
        self.bitrate = target_bitrate_kbps

    @staticmethod
    def _read_atoms(stdout):
        """Yield (atom_type, atom_bytes) one MP4 atom at a time.

        Each ISO BMFF atom is `[size:4][type:4][...payload]`. The fragmented
        MP4 stream from ffmpeg is `ftyp moov` (init) + `moof mdat` pairs
        (frags). Reading by atom keeps NAL units intact — the previous fixed
        65 KB read corrupted moof/mdat boundaries and Pegasus rejected the
        clip with "Invalid NAL unit size".
        """
        while True:
            header = b""
            while len(header) < 8:
                chunk = stdout.read(8 - len(header))
                if not chunk:
                    return
                header += chunk
            size = int.from_bytes(header[0:4], "big")
            atype = header[4:8]
            if size == 1:
                ext = b""
                while len(ext) < 8:
                    c = stdout.read(8 - len(ext))
                    if not c:
                        return
                    ext += c
                size = int.from_bytes(ext, "big")
                header += ext
            if size < len(header):
                return
            payload = b""
            remaining = size - len(header)
            while remaining > 0:
                c = stdout.read(remaining)
                if not c:
                    return
                payload += c
                remaining -= len(c)
            yield atype, header + payload

    def run(self):
        import subprocess, time
        cmd = [
            # Use module-level resolved binary (PATH probe with /opt/bin fallback)
            # so this works under ggc_user where PATH may omit /opt/bin.
            _FFMPEG_BIN, "-loglevel", "error",
            "-rtsp_transport", "tcp",
            "-i", self.rtsp_url,
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
            "-b:v", f"{self.bitrate}k", "-r", "15", "-g", "15",
            "-an",
            "-f", "mp4",
            "-movflags", "frag_keyframe+empty_moov+default_base_moof+faststart",
            "-frag_duration", "1000000",  # 1 s
            "pipe:1",
        ]
        while not self.stop.is_set():
            # stderr=DEVNULL: ffmpeg's stderr is not drained by us, so a PIPE
            # would eventually fill (~64KB on Linux) and block ffmpeg's writes,
            # which can stall the entire pipeline. We don't need the diagnostic
            # output here — kvssink branch logs to a file already.
            # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed cmd list; rtsp_url is admin-config, passed as an -i arg (not a shell string)
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # nosec B603
            try:
                pending = b""
                pending_kinds: list[bytes] = []
                eof = True
                for atype, atom in self._read_atoms(proc.stdout):
                    if self.stop.is_set():
                        eof = False
                        break
                    pending += atom
                    pending_kinds.append(atype)
                    # Flush the init segment once `moov` arrives, and every
                    # media frag once `mdat` closes the moof+mdat pair.
                    flush = atype == b"mdat" or (
                        atype == b"moov" and b"ftyp" in pending_kinds
                    )
                    if flush:
                        self.rb.push(pending, time.time())
                        pending = b""
                        pending_kinds = []
                if eof:
                    log.warning("ffmpeg ringbuffer pipe closed; restarting")
            finally:
                # Terminate + wait reaps the child to avoid zombies. If SIGTERM
                # doesn't take within 2s (e.g. ffmpeg stuck on RTSP teardown),
                # escalate to SIGKILL and reap.
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=1)
                    except Exception:
                        pass
                except Exception:
                    pass
            if not self.stop.is_set():
                self.stop.wait(2.0)  # back off before restart


class EngagementState:
    """5-second sliding window of motion ticks + idle streak counter.

    `tick(moved)` is called once per heartbeat (1Hz) by the heartbeat
    loop — single-writer to keep the deque race-free.
    """

    def __init__(self, window_secs: int = 5, idle_threshold_ticks: int = 5):
        self.window = collections.deque(maxlen=window_secs)
        self.idle_streak = 0
        self._idle_threshold = idle_threshold_ticks

    def tick(self, moved: bool) -> None:
        self.window.append(bool(moved))
        self.idle_streak = 0 if moved else self.idle_streak + 1

    def snapshot(self) -> dict:
        return {
            "moved_in_last_1s": bool(self.window[-1]) if self.window else False,
            "total_moves_in_window": int(sum(self.window)),
        }

    def is_still_engaged(self, threshold: int = 2) -> bool:
        return int(sum(self.window)) >= threshold

    def should_end_cycle(self) -> bool:
        return self.idle_streak >= self._idle_threshold


class RtspKvsCapture:
    """
    - OpenCV로 RTSP → capture_fps 속도로 frames_queue에 BGR 프레임 공급
    - KVS 스트리밍: 별도 Python subprocess(GStreamer kvssink)로 실행
    """
    def __init__(self, rtsp_url: str, stream_name: str, region: str,
                 capture_fps: int, frames_queue, stop_event: threading.Event):
        self.rtsp_url = rtsp_url
        self.stream_name = stream_name
        self.region = region
        self.capture_fps = capture_fps
        self.frames_queue = frames_queue
        self.stop_event = stop_event

    def _ensure_stream(self):
        kv = boto3.client("kinesisvideo", region_name=self.region)
        try:
            kv.describe_stream(StreamName=self.stream_name)
            log.info("KVS stream exists: %s", self.stream_name)
        except kv.exceptions.ResourceNotFoundException:
            kv.create_stream(StreamName=self.stream_name, DataRetentionInHours=1)
            log.info("KVS stream created: %s", self.stream_name)

    def _start_kvs_subprocess(self):
        script_path = "/tmp/_wine_kvs_gst.py"  # nosec B108  # nosemgrep: hardcoded-tmp-path -- single-tenant NVR device; see SECURITY doc §2a
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(KVS_GST_SCRIPT)
        env = os.environ.copy()
        # Probe whichever kvs.producer version is actually installed — a
        # hardcoded version path silently breaks when the deployment bumps
        # (subprocess.Popen fails at cwd= and the watchdog thread dies
        # before logging anything, leaving the KVS stream empty).
        import glob
        _kvs_root = "/greengrass/v2/packages/artifacts/com.demo.nvr.kvs.producer"
        _kvs_dirs = sorted(d for d in glob.glob(f"{_kvs_root}/*") if os.path.isdir(d))
        kvs_artifacts = _kvs_dirs[-1] if _kvs_dirs else "/opt/kvs-sdk/build"
        log.info("KVS subprocess cwd=%s (probed from %s)", kvs_artifacts, _kvs_root)
        env["GST_PLUGIN_PATH"] = f"{kvs_artifacts}:/opt/kvs-sdk/build"
        env["LD_LIBRARY_PATH"] = "/opt/kvs-sdk/build:/opt/kvs-sdk/build/dependency/libkvscproducer/kvscproducer-src:" + env.get("LD_LIBRARY_PATH", "")
        # kvssink가 ../kvs_log_configuration을 상대경로로 찾으므로 cwd를 artifacts 디렉토리로 설정
        # Close a log handle left open by a previous (restarted) subprocess so
        # each restart doesn't leak an fd.
        prev_log = getattr(self, "_kvs_log_file", None)
        if prev_log is not None and not prev_log.closed:
            prev_log.close()
        log_file = open("/tmp/_wine_kvs_gst.log", "w", encoding="utf-8")  # nosec B108  # nosemgrep -- single-tenant NVR temp log; fd intentionally held for subprocess stdout/stderr, closed on restart
        self._kvs_log_file = log_file
        # nosemgrep: dangerous-subprocess-use-audit -- shell=False; args are sys.executable + generated script + config values, no shell string
        proc = subprocess.Popen(  # nosec B603
            [sys.executable, script_path, self.rtsp_url, self.stream_name, self.region],
            env=env,
            cwd=kvs_artifacts,
            stdout=log_file,
            stderr=log_file,
        )
        log.info("KVS GStreamer subprocess started (pid=%d)", proc.pid)
        return proc

    def _kvs_watchdog(self):
        """KVS 서브프로세스가 죽으면 재시작하는 watchdog 스레드."""
        proc = self._start_kvs_subprocess()
        while not self.stop_event.is_set():
            ret = proc.poll()
            if ret is not None:
                log.warning("KVS subprocess exited (rc=%d), restarting in 5s...", ret)
                self.stop_event.wait(5)
                if not self.stop_event.is_set():
                    proc = self._start_kvs_subprocess()
            else:
                self.stop_event.wait(3)
        if proc.poll() is None:
            proc.terminate()
        _lf = getattr(self, "_kvs_log_file", None)
        if _lf is not None and not _lf.closed:
            _lf.close()

    def run(self):
        self._ensure_stream()

        watchdog_thread = threading.Thread(target=self._kvs_watchdog, daemon=True)
        watchdog_thread.start()

        while not self.stop_event.is_set():
            cap = cv2.VideoCapture(self.rtsp_url)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            if not cap.isOpened():
                log.warning("RTSP open failed, retry in 5s")
                self.stop_event.wait(5)
                continue

            log.info("RTSP connected for inference: %s", self.rtsp_url)
            interval = 1.0 / self.capture_fps
            last_t = 0.0

            try:
                while not self.stop_event.is_set():
                    ret, frame = cap.read()
                    if not ret:
                        log.warning("RTSP read failed, reconnecting...")
                        break
                    now = time.monotonic()
                    if now - last_t >= interval:
                        last_t = now
                        try:
                            self.frames_queue.put_nowait(frame.copy())
                        except Exception:
                            try:
                                self.frames_queue.get_nowait()
                                self.frames_queue.put_nowait(frame.copy())
                            except Exception:
                                pass
            finally:
                cap.release()

            if not self.stop_event.is_set():
                self.stop_event.wait(3)


# ──────────────────────────────────────────────
# YOLO 추론 + 위치 이동 감지
# ──────────────────────────────────────────────

class WineSelectAnalyzer:
    def __init__(self, args):
        self.thing = args.thing
        self.camera_id = args.camera_id
        self.rtsp_url = args.rtsp_url
        self.region = args.region
        self.stream_name = args.stream_name or args.camera_id
        self.model_path = args.model_path
        self.confidence = args.confidence
        self.capture_fps = args.capture_fps
        self.wine_count = args.wine_count
        self.move_threshold_px = args.move_threshold_px
        self.event_delay_secs = args.event_delay_secs
        self.cycle_cooldown_secs = getattr(args, "cycle_cooldown_secs", 30)
        self.consec_move_frames = args.consec_move_frames

        # 2.0.0: thing-based topic prefix (env-agnostic). WINE_ENV still flows
        # in the Lambda payload so the booth-wine-agent picks the right DDB
        # partition.
        self.detect_topic = f"demo/{self.thing}/booth/event"
        self.trigger_topic = f"demo/{self.thing}/booth/trigger"
        self.heartbeat_topic = f"demo/{self.thing}/booth/heartbeat"
        self.cycle_end_topic = f"demo/{self.thing}/booth/cycle_end"
        self.detection_topic = f"demo/{self.thing}/booth/detection"
        # Dual-publish alias under the legacy `demo/wine/...` namespace
        # so the existing dashboard router (which still parses by env) keeps
        # working until the frontend gets the new thing-aware router. The
        # legacy topic carried camera id `booth-bar-{env}` — keep that shape.
        self.detect_topic_legacy = f"demo/wine/booth-bar-{WINE_ENV}/event"
        self.heartbeat_topic_legacy = f"demo/wine/booth-bar-{WINE_ENV}/heartbeat"
        self.cycle_end_topic_legacy = f"demo/wine/booth-bar-{WINE_ENV}/cycle_end"
        self.detection_topic_legacy = f"demo/wine/booth-bar-{WINE_ENV}/detection"
        self.heartbeat_hz = getattr(args, "heartbeat_hz", 1)
        self.idle_timeout_secs = getattr(args, "idle_timeout_secs", 5)

        import torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        log.info("Loading model %s on %s ...", self.model_path, self.device)
        self.model = YOLO(self.model_path)
        self.model.to(self.device)
        log.info("Model loaded.")

        self.iot = _get_iot_data_client(self.region)
        self._lambda = _make_lambda_client(self.region)
        self._fn_name = LAMBDA_FUNCTION_NAME

        # 위치 추적 상태
        self._prev_boxes: list = []          # 이전 프레임의 와인 박스 [x1,y1,x2,y2]
        self._move_streak: int = 0           # 연속 이동 감지 프레임 수
        self._pending_event_at: float = 0.0  # 이벤트 발행 예정 시각 (0=없음)
        self._cooldown_until: float = 0.0    # 쿨다운 종료 시각 (이동 감지 억제)
        self._event_lock = threading.Lock()
        self._cycle_id: str | None = None
        self._engagement: EngagementState | None = None
        self._heartbeat_thread: threading.Thread | None = None
        self._motion_pending: bool = False
        self._cycle_lock = threading.Lock()

        # capture/inference/relay split.
        #   _frames_queue   : capture → relay (drop-oldest, every captured frame)
        #   _infer_queue    : relay  → inference (subsampled to 2 Hz)
        #   _webrtc_queue   : relay  → KVS WebRTC track (drop-oldest, capture cadence)
        # Inference no longer sits between capture and WebRTC, so YOLO11l
        # latency on CPU (~750ms/frame) can no longer cap WebRTC fps.
        self._frames_queue = queue.Queue(maxsize=2)
        self._infer_queue: queue.Queue = queue.Queue(maxsize=1)
        self._webrtc_queue: queue.Queue = queue.Queue(maxsize=2)
        # Latest detections published by inference loop, consumed by relay
        # loop to bake bbox onto every WebRTC frame at capture cadence.
        self._latest_detections: list = []
        self._latest_lock = threading.Lock()
        self._webrtc_channel = getattr(args, "signaling_channel", "") or f"{self.camera_id}-signaling"
        self._stop_event = threading.Event()

        self._ringbuffer = Mp4RingBuffer(max_chunks=12)  # 12 s headroom for 10 s window

    def _new_cycle_id(self) -> str:
        return f"{int(time.time())}-{secrets.token_hex(6)}"

    @staticmethod
    def _draw_overlay(frame_bgr: np.ndarray, detections: list) -> np.ndarray:
        """Bake wine/bottle bboxes onto a copy of frame_bgr. Cheap (~ms even at
        1080p) so it can run on every capture frame even when inference is
        downsampled to 2 Hz."""
        out = frame_bgr.copy()
        for det in detections:
            x1, y1, x2, y2 = det["bbox"]
            cv2.rectangle(out, (x1, y1), (x2, y2), (180, 116, 244), 2)
            label_text = f"{det['label']} {det['confidence']:.2f}"
            (tw, th), _ = cv2.getTextSize(
                label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1
            )
            cv2.rectangle(
                out, (x1, y1 - th - 6), (x1 + tw + 4, y1), (180, 116, 244), -1
            )
            cv2.putText(
                out, label_text, (x1 + 2, y1 - 4),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA,
            )
        return out

    def _infer(self, frame_bgr) -> tuple[list, list]:
        """YOLO 추론. Returns (boxes, detections):
          boxes      : [[x1,y1,x2,y2], ...]                — 이동 추적용 (원본 픽셀)
          detections : [{label, confidence, bbox}, ...]    — bbox overlay 발행용 (원본 픽셀)

        Annotated frame is no longer returned here — _draw_overlay() can repaint
        the latest detections onto every capture frame at WebRTC fps without
        re-running YOLO.
        """
        img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        results = self.model(img, conf=self.confidence, verbose=False, device=self.device)
        boxes: list = []
        detections: list = []
        all_labels = []
        for r in results:
            for box in r.boxes:
                label = self.model.names[int(box.cls)].lower()
                conf_v = float(box.conf[0])
                all_labels.append(f"{label}:{conf_v:.2f}")
                if "wine" in label or "bottle" in label or "book" in label:
                    x1, y1, x2, y2 = [round(v) for v in box.xyxy[0].tolist()]
                    boxes.append([x1, y1, x2, y2])
                    detections.append({
                        "label": label,
                        "confidence": round(conf_v, 3),
                        "bbox": [x1, y1, x2, y2],
                    })
        if all_labels:
            log.info("All detections: %s", ", ".join(all_labels))
        return boxes, detections

    def _check_movement(self, curr_boxes: list, detected_at: str):
        """이전 프레임과 현재 프레임의 박스를 비교해 이동 감지."""
        # 쿨다운 중에는 이동 감지 억제
        if time.monotonic() < self._cooldown_until:
            self._prev_boxes = curr_boxes
            self._move_streak = 0
            return

        if not self._prev_boxes or not curr_boxes:
            self._prev_boxes = curr_boxes
            self._move_streak = 0
            return

        matched = _match_boxes(self._prev_boxes, curr_boxes)
        moved = False
        move_details = []

        for pi, ci in matched:
            prev_c = _center(self._prev_boxes[pi])
            curr_c = _center(curr_boxes[ci])
            dist = _distance(prev_c, curr_c)
            if dist >= self.move_threshold_px:
                moved = True
                move_details.append({
                    "prev_center": [round(prev_c[0]), round(prev_c[1])],
                    "curr_center": [round(curr_c[0]), round(curr_c[1])],
                    "distance_px": round(dist, 1),
                })
                log.info("Wine moved: dist=%.1fpx center %s→%s",
                         dist, prev_c, curr_c)

        self._prev_boxes = curr_boxes

        if moved:
            # Signal heartbeat thread that motion happened in this 1s window
            if self._engagement is not None:
                self._motion_pending = True
            self._move_streak += 1
            if self._move_streak >= self.consec_move_frames:
                self._move_streak = 0
                self._schedule_event(detected_at, move_details, curr_boxes)
        else:
            self._move_streak = 0

    def _fire_event(self, payload: dict, detected_at: str, source: str = "auto"):
        """T+0: detect_topic 발행 (모니터링).
        T+event_delay_secs: boto3.lambda.invoke(booth_wine_agent) — clip_b64
        + heartbeat 집계 첨부 (1.2.0+).
        """
        now = time.monotonic()
        fire_at = now + self.event_delay_secs

        with self._event_lock:
            # 쿨다운 설정: 감지 시점부터 cycle_cooldown_secs까지 억제
            self._cooldown_until = now + self.cycle_cooldown_secs
            self._pending_event_at = fire_at
        log.info("[%s] Wine event — detect published, Lambda trigger in %ds (cycle_id=%s)",
                 source, self.event_delay_secs, payload.get("cycle_id"))

        # 즉시 발행 (모니터링용)
        _publish_iot(self.iot, self.detect_topic, payload)
        _publish_iot(self.iot, self.detect_topic_legacy, payload)

        cycle_id_at_fire = payload.get("cycle_id")

        def _delayed():
            remaining = fire_at - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            with self._event_lock:
                if self._pending_event_at != fire_at:
                    return
                self._pending_event_at = 0.0

            # Enrich Lambda trigger payload with engagement summary
            with self._cycle_lock:
                eng = self._engagement
            snap = eng.snapshot() if eng else {
                "moved_in_last_1s": False, "total_moves_in_window": 0,
            }
            still_moving = eng.is_still_engaged(threshold=2) if eng else False

            # Slice ringbuffer for the last 10 s (T-10 .. T+0 wallclock since we
            # fire at detected_at + event_delay_secs which is now 10s — the
            # window seen is effectively [detected_at - 0, detected_at + 10],
            # which lines up with the captured "before+after" frames).
            now = time.time()
            window_start = now - 10.0
            window_end = now
            chunks = self._ringbuffer.slice_window(window_start, window_end)
            raw_bytes = self._ringbuffer.concat(chunks)
            log.info("ringbuffer slice: chunks=%d bytes=%d", len(chunks), len(raw_bytes))
            mp4_bytes = _remux_for_pegasus(raw_bytes) or raw_bytes
            log.info("remuxed mp4: bytes=%d", len(mp4_bytes))

            detected_at_iso = payload.get("detected_at") or _isoformat_now()
            clip_start_iso = _isoformat_offset(detected_at_iso, -5)
            clip_end_iso   = _isoformat_offset(detected_at_iso, +5)

            invoke_payload = {
                "cycle_id": cycle_id_at_fire,
                "thing": self.thing,
                "wine_env": WINE_ENV,  # 2.0.0: pick the right DDB partition
                "camera_id": self.camera_id,
                "detected_at": detected_at_iso,
                "still_moving": bool(still_moving),
                "heartbeat_summary": {
                    "ticks_with_motion": int(snap["total_moves_in_window"]),
                    "total_moves": int(snap["total_moves_in_window"]),
                },
                "clip_start": clip_start_iso,
                "clip_end":   clip_end_iso,
                "clip_b64":   base64.b64encode(mp4_bytes).decode("ascii"),
                "clip_mime":  "video/mp4",
            }
            body = json.dumps(invoke_payload).encode("utf-8")
            log.info("invoking lambda %s payload_bytes=%d", self._fn_name, len(body))
            try:
                self._lambda.invoke(
                    FunctionName=self._fn_name,
                    InvocationType="RequestResponse",
                    Payload=body,
                )
                log.info("lambda invoke ok")
            except Exception as e:
                log.error("lambda invoke failed: %s", e)

        threading.Thread(target=_delayed, daemon=True).start()

    def _schedule_event(self, detected_at: str, move_details: list, curr_boxes: list):
        with self._cycle_lock:
            if self._cycle_id is not None:
                log.info("Cycle already active (cycle_id=%s); skipping new schedule.",
                         self._cycle_id)
                return
            self._cycle_id = self._new_cycle_id()
            self._engagement = EngagementState(
                window_secs=max(1, self.heartbeat_hz * 5),
                idle_threshold_ticks=self.idle_timeout_secs * max(1, self.heartbeat_hz),
            )

        with self._event_lock:
            if self._pending_event_at > 0:
                log.info("Event already scheduled, skipping duplicate.")
                return

        payload = {
            "event_type": "wine_moved",
            "camera_id": self.camera_id,
            "stream_name": self.stream_name,
            "detected_at": detected_at,
            "wine_count": len(curr_boxes),
            "move_details": move_details,
            "cycle_id": self._cycle_id,
        }
        self._fire_event(payload, detected_at, source="auto")
        self._start_heartbeat()

    def _start_heartbeat(self):
        if self._heartbeat_thread is not None and self._heartbeat_thread.is_alive():
            return
        self._heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            daemon=True,
            name=f"hb-{self.camera_id}",
        )
        self._heartbeat_thread.start()
        log.info("Heartbeat thread started for cycle_id=%s", self._cycle_id)

    def _heartbeat_loop(self):
        period = 1.0 / max(1, self.heartbeat_hz)
        tick = 0
        while not self._stop_event.is_set():
            with self._cycle_lock:
                cid = self._cycle_id
                eng = self._engagement
            if cid is None or eng is None:
                return
            tick += 1
            moved = self._motion_pending
            self._motion_pending = False
            eng.tick(moved)
            snap = eng.snapshot()
            hb_payload = {
                "cycle_id": cid,
                "tick": tick,
                **snap,
            }
            _publish_iot(self.iot, self.heartbeat_topic, hb_payload)
            _publish_iot(self.iot, self.heartbeat_topic_legacy, hb_payload)
            if eng.should_end_cycle():
                log.info("Cycle %s idle %ds — ending", cid, self.idle_timeout_secs)
                self._on_cycle_end(cid)
                return
            self._stop_event.wait(period)

    def _on_cycle_end(self, cycle_id: str):
        with self._cycle_lock:
            if self._cycle_id != cycle_id:
                return
            self._cycle_id = None
            self._engagement = None
        _publish_iot(self.iot, self.cycle_end_topic, {"cycle_id": cycle_id})
        _publish_iot(self.iot, self.cycle_end_topic_legacy, {"cycle_id": cycle_id})
        log.info("cycle_end published: %s", cycle_id)

    def _on_manual_trigger(self, topic, payload_bytes):
        """demo/{thing}/booth/trigger 수신 시 수동으로 이벤트 발행."""
        try:
            body = json.loads(payload_bytes.decode())
        except Exception:
            body = {}
        detected_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        with self._cycle_lock:
            if self._cycle_id is not None:
                log.info("Manual trigger ignored — cycle already active (cycle_id=%s)",
                         self._cycle_id)
                return
            self._cycle_id = self._new_cycle_id()
            self._engagement = EngagementState(
                window_secs=max(1, self.heartbeat_hz * 5),
                idle_threshold_ticks=self.idle_timeout_secs * max(1, self.heartbeat_hz),
            )

        payload = {
            "event_type": "wine_moved",
            "camera_id": self.camera_id,
            "stream_name": self.stream_name,
            "detected_at": detected_at,
            "wine_count": body.get("wine_count", 0),
            "move_details": [],
            "trigger": "manual",
            "cycle_id": self._cycle_id,
        }
        log.info("Manual trigger received from topic=%s", topic)
        self._fire_event(payload, detected_at, source="manual")
        self._start_heartbeat()

    def _subscribe_trigger(self):
        """Greengrass IPC로 수동 트리거 토픽을 구독."""
        try:
            ipc = GreengrassCoreIPCClientV2()

            def _handler(event):
                try:
                    msg = event.message
                    self._on_manual_trigger(msg.topic_name, msg.payload)
                except Exception:
                    log.error("Trigger handler error:\n%s", traceback.format_exc())

            _, op = ipc.subscribe_to_iot_core(
                topic_name=self.trigger_topic,
                qos="1",
                on_stream_event=_handler,
            )
            log.info("Subscribed to trigger topic: %s", self.trigger_topic)
            op.get_response().result(timeout=10)
            # 스트림이 열려 있는 동안 유지
            while not self._stop_event.is_set():
                self._stop_event.wait(5)
        except Exception:
            log.error("Trigger subscribe failed:\n%s", traceback.format_exc())

    def _relay_loop(self):
        """Capture → relay → WebRTC, at full capture cadence.

        Pulls every captured frame, bakes the most recent detections onto a
        copy (cheap cv2.rectangle/putText), pushes to _webrtc_queue at the
        native capture rate. Every Nth frame is *also* forwarded to the
        inference queue so YOLO can run at ~2 Hz on a separate thread without
        blocking video.

        Decoupling is the whole point: when inference and relay
        run on the same thread, YOLO11l latency (~750 ms/frame on CPU)
        capped WebRTC at ~1.3 fps regardless of capture_fps.
        """
        infer_every_n = max(1, self.capture_fps // 2)
        frame_idx = 0
        while not self._stop_event.is_set():
            try:
                frame = self._frames_queue.get(timeout=2.0)
            except Exception:
                continue

            try:
                # Sub-sample to inference at ~2 Hz. drop-newest if inference
                # is still busy on the previous frame; we'd rather skip than
                # accumulate stale frames waiting in front of the model.
                if (frame_idx % infer_every_n) == 0:
                    try:
                        self._infer_queue.put_nowait(frame)
                    except queue.Full:
                        pass  # inference is behind — skip this slot
                frame_idx += 1

                with self._latest_lock:
                    detections_snapshot = list(self._latest_detections)
                annotated = self._draw_overlay(frame, detections_snapshot)
                try:
                    self._webrtc_queue.put_nowait(annotated)
                except queue.Full:
                    try:
                        self._webrtc_queue.get_nowait()
                        self._webrtc_queue.put_nowait(annotated)
                    except Exception:
                        pass
            except Exception:
                log.error("Relay error:\n%s", traceback.format_exc())

    def _inference_loop(self):
        """YOLO + movement check + IoT publish — runs on its own thread at
        whatever rate the model can sustain. Reads from _infer_queue (filled
        by _relay_loop at ~2 Hz) and updates self._latest_detections.
        """
        last_log = 0.0
        while not self._stop_event.is_set():
            try:
                frame = self._infer_queue.get(timeout=2.0)
            except Exception:
                continue

            try:
                fh, fw = frame.shape[0], frame.shape[1]
                detected_at = time.strftime(
                    "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
                )
                curr_boxes, detections = self._infer(frame)

                with self._latest_lock:
                    self._latest_detections = detections

                det_payload = {
                    "camera_id": self.camera_id,
                    "captured_at": detected_at,
                    "frame_width": int(fw),
                    "frame_height": int(fh),
                    "detections": detections,
                }
                _publish_iot(self.iot, self.detection_topic, det_payload)
                _publish_iot(
                    self.iot, self.detection_topic_legacy, det_payload
                )

                now = time.monotonic()
                if now - last_log >= 5.0:
                    log.info(
                        "Inference: %d wine/bottle boxes detected",
                        len(curr_boxes),
                    )
                    last_log = now

                self._check_movement(curr_boxes, detected_at)
            except Exception:
                log.error("Inference error:\n%s", traceback.format_exc())

    def run(self):
        capture = RtspKvsCapture(
            rtsp_url=self.rtsp_url,
            stream_name=self.stream_name,
            region=self.region,
            capture_fps=self.capture_fps,
            frames_queue=self._frames_queue,
            stop_event=self._stop_event,
        )

        infer_thread = threading.Thread(
            target=self._inference_loop, daemon=True, name="wine-inference",
        )
        infer_thread.start()

        relay_thread = threading.Thread(
            target=self._relay_loop, daemon=True, name="wine-relay",
        )
        relay_thread.start()

        capture_thread = threading.Thread(target=capture.run, daemon=True)
        capture_thread.start()

        trigger_thread = threading.Thread(target=self._subscribe_trigger, daemon=True)
        trigger_thread.start()

        # KVS WebRTC master — shares the same YOLO frame stream so the
        # dashboard sees ~1s-latency live video during idle/analyzing modes.
        # Channel auto-created on first connect by webrtc_master.
        try:
            from webrtc_master import run_webrtc_master
            webrtc_thread = threading.Thread(
                target=run_webrtc_master,
                args=(self.camera_id, self._webrtc_channel, self.region,
                      self._webrtc_queue, max(1, self.capture_fps)),
                daemon=True,
                name="webrtc-master",
            )
            webrtc_thread.start()
            log.info("WebRTC master thread started (channel=%s)", self._webrtc_channel)
        except Exception:
            log.exception("WebRTC master thread failed to start; continuing without it")

        producer = _Mp4FragProducer(
            rtsp_url=self.rtsp_url,
            ringbuffer=self._ringbuffer,
            stop_event=self._stop_event,
            target_bitrate_kbps=3000,
        )
        producer_thread = threading.Thread(target=producer.run, daemon=True,
                                           name="mp4-ringbuffer")
        producer_thread.start()

        def _stop(sig, frame):
            log.info("Signal %s — stopping", sig)
            self._stop_event.set()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        self._stop_event.wait()
        log.info("Shutdown complete.")


# ──────────────────────────────────────────────
# Entry point
# ──────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--thing", required=True,
                   help="Greengrass Thing name (used as topic prefix)")
    p.add_argument("--camera-id", required=True)
    p.add_argument("--rtsp-url", required=True)
    p.add_argument("--region", default="ap-northeast-2")
    p.add_argument("--stream-name", default="",
                   help="KVS stream name (default: same as camera-id)")
    p.add_argument("--signaling-channel", default="",
                   help="KVS WebRTC signaling channel name (default: {camera_id}-signaling)")
    p.add_argument("--model-path", default="/opt/yolo_models/yolo11l.pt")
    p.add_argument("--confidence", type=float, default=0.3)
    p.add_argument("--capture-fps", type=int, default=2,
                   help="추론용 캡처 프레임 수/초 (default: 2)")
    p.add_argument("--wine-count", type=int, default=2,
                   help="정상 상태 와인 병 수 (현재 로깅용)")
    p.add_argument("--move-threshold-px", type=float, default=30.0,
                   help="이동 감지 최소 픽셀 거리 (default: 30)")
    p.add_argument("--event-delay-secs", type=int, default=10,
                   help="이동 감지 후 event 발행까지 대기 시간(초) (default: 10)")
    p.add_argument("--cycle-cooldown-secs", type=int, default=30,
                   help="cycle 종료 후 다음 cycle 시작까지 차단 시간(초) (default: 30)")
    p.add_argument("--consec-move-frames", type=int, default=2,
                   help="이동 확정까지 연속 감지 프레임 수 (default: 2)")
    return p.parse_args()


if __name__ == "__main__":
    _args = parse_args()
    WineSelectAnalyzer(_args).run()
