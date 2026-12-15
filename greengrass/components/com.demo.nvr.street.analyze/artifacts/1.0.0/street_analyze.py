"""Entrypoint for com.demo.nvr.street.analyze.

Asyncio tasks coordinate via shared state:
  - capture_loop:    cv2 frame_queue feed
  - inference_loop:  YOLO+ByteTrack on frames; emit MQTT result + annotate frame
  - trigger_loop:    rule eval → ring slice → Lambda.invoke
  - narrative_loop: periodic ring slice → demo-street-narrator invoke
    so the dashboard always has fresh narrative even when no zone-dwell or
    line-burst trigger fires. Decoupled from trigger_loop so the rare event
    path can still race in with kind=zone_dwell/line_burst.

ring_loop (ffmpeg subprocess for ring buffer chunks) and webrtc_loop run
alongside.
"""
from __future__ import annotations
import argparse, asyncio, logging, signal
import json
import queue as thread_queue
import time
import base64
import uuid
from datetime import datetime, timezone

import boto3

from rtsp_capture import RtspCapture
from ring_buffer import Mp4RingBuffer
from yolo_tracker import Yolo11ByteTrack, LineCrossingZone
from trigger_router import TriggerRouter
from lambda_invoker import LambdaInvoker
from rtsp_reload_listener import RtspReloadListener
from webrtc_master import KvsWebRtcMaster

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s street.analyze %(message)s")
log = logging.getLogger(__name__)


_ZONE_BGR = {
    "zone_aware":          (255, 211,  34),   # cyan  — 인식권 (그냥 통행)
    "zone_approach":       ( 11, 158, 245),   # orange — legacy single-band (호환)
    "zone_approach_left":  ( 11, 158, 245),   # orange — 부스 좌측 진입 동선
    "zone_approach_right": ( 11, 158, 245),   # orange — 부스 우측 진입 동선
    "zone_engage":         ( 64, 220,  64),   # green  — 응대권
    "zone_staff":          ( 32,  32, 220),   # red    — 직원존
}


def _draw_zones(annotated, zones_dict: dict, line_pass: dict | None) -> None:
    """In-place overlay of zone polygons + counting line on a BGR frame.

    Coordinates in zones_dict / line_pass are normalized 0..1.
    Polygon edges are drawn at full opacity, fills are 15% alpha.
    """
    import cv2
    import numpy as np
    h, w = annotated.shape[:2]
    overlay = annotated.copy()
    for zid, z in zones_dict.items():
        color = _ZONE_BGR.get(zid, (200, 200, 200))
        pts = np.array(
            [[int(x * w), int(y * h)] for x, y in z["polygon"]],
            np.int32,
        )
        cv2.polylines(annotated, [pts], True, color, 2, cv2.LINE_AA)
        cv2.fillPoly(overlay, [pts], color)
        cx, cy = pts.min(axis=0)
        cv2.putText(
            annotated, zid, (cx + 4, cy + 18),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA,
        )
    cv2.addWeighted(overlay, 0.15, annotated, 0.85, 0, annotated)
    if line_pass and line_pass.get("direction") == "horizontal":
        y_line = int(float(line_pass["y"]) * h)
        cv2.line(annotated, (0, y_line), (w, y_line), (255, 255, 255), 1, cv2.LINE_AA)


def _hardcoded_zones() -> dict:
    """5-zone layout: aware · approach_left · engage · approach_right · staff.

    Coordinates normalized 0..1, designed for the AWS Summit booth ceiling-corner
    camera. approach가 좌/우로 분리되어 가운데 engage(부스 정면)와 양옆 진입
    동선이 구분된다. dashboard에서 left+right를 합산해 기존 approach UI에 표시.
    핵심 신호: zone_engage 점유 ∧ zone_staff 비어있음 → 응대 공백.
    """
    return {
        "zone_aware":          {"polygon": [[0.00, 0.00], [1.00, 0.00], [1.00, 0.50], [0.00, 0.24]]},
        "zone_approach_left":  {"polygon": [[0.00, 0.24], [0.30, 0.318], [0.30, 0.6446], [0.00, 0.5107]]},
        "zone_engage":         {"polygon": [[0.30, 0.318], [0.78, 0.443], [0.70, 0.8232], [0.30, 0.6446]]},
        "zone_approach_right": {"polygon": [[0.78, 0.443], [1.00, 0.50], [1.00, 0.957], [0.70, 0.8232]]},
        "zone_staff":          {"polygon": [[0.20, 0.60], [0.76, 0.85], [0.70, 1.00], [0.00, 1.00]]},
    }


class StreetAnalyzer:
    def __init__(self, args) -> None:
        self.thing = args.thing
        self.role = "street"
        self.region = args.aws_region
        self.narrative_interval_secs = max(5.0, float(args.narrative_interval_secs))
        self.narrative_window_secs = max(2.0, float(args.narrative_window_secs))
        self.cap = RtspCapture(args.rtsp_url)
        self.ring = Mp4RingBuffer(max_chunks=12)
        self.detector = Yolo11ByteTrack(model_path=args.model_path)
        self.zone = LineCrossingZone(p1=(0.1, 0.7), p2=(0.9, 0.7))
        self.trigger = TriggerRouter(zone_dwell_secs=10, line_burst_count=5)
        self.frame_queue: asyncio.Queue = asyncio.Queue(maxsize=2)
        # KvsWebRtcMaster expects a threading.Queue of *annotated* BGR frames
        # (the AnnotatedFrameTrack pulls them via run_in_executor). It is
        # separate from frame_queue (raw frames → inference) — the inference
        # loop fan-outs each result["annotated"] into this queue.
        self.annotated_queue: thread_queue.Queue = thread_queue.Queue(maxsize=2)
        self.webrtc = KvsWebRtcMaster(
            camera_id=f"{self.thing}-{self.role}",
            channel_name=args.signaling_channel,
            region=self.region,
            frame_queue=self.annotated_queue,
            fps=30,
        )
        self.invoker = LambdaInvoker(function_name=args.lambda_function, region=self.region)
        self.iot = boto3.client("iot-data", region_name=self.region)
        # Raw-frame snapshot pipeline: cache the most recent raw BGR
        # frame and periodically upload it to S3 so the admin Zone Recalibrate
        # AI gets a clean, overlay-free image for spatial reasoning.
        self._latest_raw_frame = None
        self._snapshot_bucket = (args.snapshot_bucket or "").strip()
        self._snapshot_interval_secs = float(args.snapshot_interval_secs or 300)
        self.s3 = boto3.client("s3", region_name=self.region) if self._snapshot_bucket else None
        from zone_metrics import ZoneMetrics, ZoneMetricsPublisher
        # Greengrass YAML pipe-block configs sometimes arrive empty-stringed
        # at the Run script (esp. on group deployments without configurationUpdate).
        # Fall back to a corner-top 45° trapezoid layout that matches the
        # AWS Summit booth camera angle. Operator can later override via
        # admin recalibration → recipe configurationUpdate.
        zones_raw = (args.zones or "").strip()
        if zones_raw:
            try:
                zones_dict = json.loads(zones_raw)
            except json.JSONDecodeError:
                log.warning("--zones JSON parse failed; using hardcoded trapezoid fallback")
                zones_dict = _hardcoded_zones()
        else:
            log.info("--zones empty; using hardcoded trapezoid fallback")
            zones_dict = _hardcoded_zones()
        try:
            line_pass_dict = json.loads(args.line_pass)
        except (json.JSONDecodeError, TypeError):
            line_pass_dict = {"y": 0.55, "direction": "horizontal"}
        for zid in zones_dict:
            zones_dict[zid]["polygon"] = [tuple(pt) for pt in zones_dict[zid]["polygon"]]
        self._zone_metrics_window_secs = int(args.zone_metrics_window_secs)
        self._zone_metrics_interval_secs = float(args.zone_metrics_interval_secs)
        # Cache the polygon dict so the inference loop can draw zones onto
        # each annotated frame before fanning out to KVS WebRTC.
        self._zones_dict = zones_dict
        self._line_pass_dict = line_pass_dict
        self._zm = ZoneMetrics(zones=zones_dict, line_pass=line_pass_dict,
                               window_secs=self._zone_metrics_window_secs)
        self._zm_pub = ZoneMetricsPublisher(
            iot=self.iot, thing=self.thing, role=self.role,
            zm=self._zm, window_secs=self._zone_metrics_window_secs,
        )
        self.reload_listener = RtspReloadListener(
            thing=self.thing, role=self.role, on_reload=self._on_rtsp_reload,
        )
        self._stop = asyncio.Event()
        self._latest_history: dict = {}
        self._latest_annotated = None
        self._latest_tracks_in_zone: list = []

    async def run(self) -> None:
        await asyncio.gather(
            self._capture_loop(),
            self._inference_loop(),
            self._ring_loop(),
            self._trigger_loop(),
            self._narrative_loop(),
            self._zone_metrics_loop(),
            self._snapshot_loop(),
            # KVS WebRTC MASTER: viewer가 dashboard에서 connect 하면 SDP/ICE
            # 교환 후 annotated_queue 의 BGR 프레임을 stream.
            self.webrtc.run_async(),
        )

    async def _snapshot_loop(self) -> None:
        """Upload the latest raw frame to S3 once at boot, then every
        snapshot_interval_secs (default 300 = 5min). Used by the admin Zone
        Recalibrate flow to feed Claude a clean, overlay-free image.

        Disabled if --snapshot-bucket is empty.
        """
        if not self._snapshot_bucket or self.s3 is None:
            log.info("snapshot loop disabled (no SnapshotBucket configured)")
            return
        # Wait briefly so the first capture loop iteration has populated
        # _latest_raw_frame.
        await asyncio.sleep(3)
        loop = asyncio.get_running_loop()
        while not self._stop.is_set():
            frame = self._latest_raw_frame
            if frame is not None:
                try:
                    import cv2
                    ok, encoded = cv2.imencode(
                        ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80]
                    )
                    if ok:
                        body = encoded.tobytes()
                        key = f"snapshots/{self.thing}/latest.jpg"
                        await loop.run_in_executor(
                            None,
                            lambda: self.s3.put_object(
                                Bucket=self._snapshot_bucket,
                                Key=key,
                                Body=body,
                                ContentType="image/jpeg",
                            ),
                        )
                        log.info(
                            "snapshot uploaded s3://%s/%s (%d bytes)",
                            self._snapshot_bucket, key, len(body),
                        )
                    else:
                        log.warning("snapshot: cv2.imencode failed")
                except Exception:
                    log.exception("snapshot upload failed; continuing")
            else:
                log.debug("snapshot: no raw frame cached yet")
            await asyncio.sleep(self._snapshot_interval_secs)

    async def _capture_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while not self._stop.is_set():
            try:
                frame = await loop.run_in_executor(None, lambda: next(iter(self.cap), None))
                if frame is None:
                    log.warning("cap eof — sleeping 1s before retry")
                    await asyncio.sleep(1)
                    continue
                if self.frame_queue.full():
                    self.frame_queue.get_nowait()
                await self.frame_queue.put(frame)
                # Cache the *truly raw* BGR frame (pre-YOLO-plot, pre-zone
                # overlay). The snapshot loop reads this for S3 upload so the
                # admin AI calibrator sees a clean image of the booth.
                self._latest_raw_frame = frame
            except Exception:
                log.exception("capture loop error")
                await asyncio.sleep(1)

    async def _inference_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while not self._stop.is_set():
            try:
                frame = await self.frame_queue.get()
                h, w = frame.shape[:2]
                result = await loop.run_in_executor(None, self.detector.infer, frame, w, h)
                self._publish_yolo_result(result)
                self._latest_history = result["history"]
                tracks = [
                    {"id": b["id"], "centroid": b["centroid"]}
                    for b in result["boxes"]
                ]
                self._zm.update(now=time.time(), tracks=tracks)
                self._latest_annotated = result["annotated"]
                # Overlay zones + counting line ON the annotated frame so
                # KVS WebRTC viewers (and any downstream KVS recording) see
                # zone state that matches the edge's metric calculations.
                if self._latest_annotated is not None:
                    try:
                        _draw_zones(self._latest_annotated,
                                    self._zones_dict, self._line_pass_dict)
                    except Exception:
                        log.exception("draw_zones failed; continuing")
                self._latest_tracks_in_zone = self._track_in_zone(result)
                # Fan-out annotated frame to WebRTC MASTER. Drop oldest if
                # the viewer is not consuming fast enough — staying real-time
                # matters more than every frame.
                if self._latest_annotated is not None:
                    if self.annotated_queue.full():
                        try:
                            self.annotated_queue.get_nowait()
                        except thread_queue.Empty:
                            pass
                    self.annotated_queue.put_nowait(self._latest_annotated)
            except Exception:
                log.exception("inference loop error")
                await asyncio.sleep(0.1)

    async def _trigger_loop(self) -> None:
        from yolo_tracker import count_line_crossings
        while not self._stop.is_set():
            try:
                await asyncio.sleep(0.5)
                now = time.time()
                line_crossings = count_line_crossings(self.zone, self._latest_history, frame_w=1280, frame_h=720)
                trigger = self.trigger.feed(now=now,
                                             tracks_in_zone=self._latest_tracks_in_zone,
                                             line_crossings=line_crossings)
                if trigger is None:
                    continue
                await self._handle_trigger(trigger)
            except Exception:
                log.exception("trigger loop iteration failed; continuing")
                await asyncio.sleep(1)

    async def _handle_trigger(self, trigger) -> None:
        loop = asyncio.get_running_loop()
        t0 = trigger.t - 5.0
        await asyncio.sleep(5.0)    # wait for T+5 to arrive in the buffer
        chunks = self.ring.slice_window(t0, trigger.t + 5.0)
        clip = self.ring.concat(chunks)
        clip_b64 = base64.b64encode(clip).decode("ascii")
        payload = {
            "thing": self.thing,
            "role": self.role,
            "trigger": trigger.kind,
            "t0": datetime.fromtimestamp(t0, tz=timezone.utc).isoformat(),
            "t1": datetime.fromtimestamp(trigger.t + 5.0, tz=timezone.utc).isoformat(),
            "clip_b64": clip_b64,
            "request_id": trigger.request_id,
            "meta": {},
        }
        try:
            await loop.run_in_executor(None, self.invoker.invoke, payload)
        except Exception:
            log.exception("lambda invoke failed; trigger dropped")

    async def _narrative_loop(self) -> None:
        """Periodically slice the ring and invoke demo-street-narrator.

        Rationale: the dashboard's narrative panel relied on the
        rule-based _trigger_loop, which only fires on zone_dwell/line_burst.
        For the live/recorded street feeds those events are rare, so the
        panel sat empty. Send a clip every N seconds so a narrative is
        always available; rule-driven triggers still race through.
        """
        loop = asyncio.get_running_loop()
        # Stagger the first invoke so we don't fire before the ring has data.
        await asyncio.sleep(self.narrative_window_secs + 1.0)
        while not self._stop.is_set():
            try:
                t1 = time.time()
                t0 = t1 - self.narrative_window_secs
                chunks = self.ring.slice_window(t0, t1)
                if not chunks:
                    log.info("narrative_loop: ring empty — sleeping")
                    await asyncio.sleep(self.narrative_interval_secs)
                    continue
                clip = self.ring.concat(chunks)
                if not clip:
                    log.warning("narrative_loop: empty clip after concat — skipping")
                    await asyncio.sleep(self.narrative_interval_secs)
                    continue
                payload = {
                    "thing": self.thing,
                    "role": self.role,
                    "trigger": "periodic",
                    "t0": datetime.fromtimestamp(t0, tz=timezone.utc).isoformat(),
                    "t1": datetime.fromtimestamp(t1, tz=timezone.utc).isoformat(),
                    "clip_b64": base64.b64encode(clip).decode("ascii"),
                    "request_id": str(uuid.uuid4()),
                    "meta": {"interval_secs": self.narrative_interval_secs},
                }
                try:
                    await loop.run_in_executor(None, self.invoker.invoke, payload)
                except Exception:
                    log.exception("narrative_loop: invoke failed; continuing")
            except Exception:
                log.exception("narrative_loop iteration failed; continuing")
            await asyncio.sleep(self.narrative_interval_secs)

    def _track_in_zone(self, result: dict) -> list:
        # zone == area below the line crossing zone (cy > line midpoint)
        line_y = (self.zone.p1[1] + self.zone.p2[1]) / 2
        return [b for b in result["boxes"] if b["centroid"][1] > line_y]

    def _publish_yolo_result(self, result: dict) -> None:
        """Publish YOLO+ByteTrack output on two topics.

        New (thing-aware) topic — `demo/<thing>/<role>/result` — drives the
        thing-routed dashboard. Bbox is yolo's xyxyn (normalized 0..1) so the
        frontend scales to its own canvas size; `frame_width=frame_height=1`
        signals to `useStreetAnalyticsStore.ingestDetection` that the coords
        are already normalized.

        Legacy alias — `demo/nvr/<thing>-<role>/result` — keeps the existing
        dashboard router (which parses `demo/nvr/<camera>/result`) working
        during the namespace transition. Same payload.
        """
        captured_at = datetime.now(timezone.utc).isoformat()
        detections = []
        person_count = 0
        vehicle_counts = {"bicycle": 0, "car": 0, "motorcycle": 0, "bus": 0, "truck": 0}
        for b in result["boxes"]:
            x1, y1, x2, y2 = b["bbox"]
            label = b.get("label", "object")
            detections.append({
                "label": label,
                "confidence": round(float(b.get("confidence", 0.0)), 3),
                "bbox": [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)],
                "track_id": b["id"],
            })
            if label == "person":
                person_count += 1
            elif label in vehicle_counts:
                vehicle_counts[label] += 1
        vehicle_total = sum(vehicle_counts.values())
        body = {
            "thing": self.thing,
            "role": self.role,
            "camera_id": f"{self.thing}-{self.role}",
            "captured_at": captured_at,
            "detected_at": captured_at,
            "frame_width": 1,
            "frame_height": 1,
            "detections": detections,
            "tracks": [{"id": b["id"], "centroid": b["centroid"]} for b in result["boxes"]],
            "counts": {"person": person_count},
            "vehicle_total": vehicle_total,
            "vehicle_counts": vehicle_counts,
        }
        payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
        new_topic = f"demo/{self.thing}/{self.role}/result"
        legacy_topic = f"demo/nvr/{self.thing}-{self.role}/result"
        for topic in (new_topic, legacy_topic):
            try:
                self.iot.publish(topic=topic, qos=0, payload=payload)
            except Exception:
                log.exception("publish result failed topic=%s", topic)

    async def _ring_loop(self) -> None:
        """ffmpeg subprocess reads RTSP and emits fragmented MP4 atoms.

        Reads atom-by-atom (size:4 + type:4 + payload) and pushes one fragment
        per ringbuffer entry. The previous 64 KB blind read split moof/mdat
        across chunk boundaries, which corrupted the H.264 bitstream when the
        cloud Lambda concat'd the slice — the agent saw `Invalid NAL unit
        size` from ffmpeg and rejected the clip.
        """
        async def read_exact(stdout, n):
            buf = b""
            while len(buf) < n:
                c = await stdout.read(n - len(buf))
                if not c:
                    return None
                buf += c
            return buf

        while not self._stop.is_set():
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg", "-loglevel", "error", "-rtsp_transport", "tcp",
                "-i", self.cap.url,
                "-c", "copy", "-f", "mp4",
                "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
                "-frag_duration", "1000000",
                "pipe:1",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                pending = b""
                pending_kinds: list[bytes] = []
                while not self._stop.is_set():
                    header = await read_exact(proc.stdout, 8)
                    if header is None:
                        log.warning("ring ffmpeg pipe EOF — restarting")
                        break
                    size = int.from_bytes(header[0:4], "big")
                    atype = header[4:8]
                    if size == 1:
                        ext = await read_exact(proc.stdout, 8)
                        if ext is None:
                            break
                        size = int.from_bytes(ext, "big")
                        header += ext
                    if size < len(header):
                        log.warning("ring malformed atom size=%d type=%s", size, atype)
                        break
                    payload = await read_exact(proc.stdout, size - len(header))
                    if payload is None:
                        break
                    atom = header + payload
                    pending += atom
                    pending_kinds.append(atype)
                    flush = atype == b"mdat" or (
                        atype == b"moov" and b"ftyp" in pending_kinds
                    )
                    if flush:
                        self.ring.push(pending, time.time())
                        pending = b""
                        pending_kinds = []
            finally:
                try:
                    proc.terminate()
                    await asyncio.wait_for(proc.wait(), timeout=2)
                except (asyncio.TimeoutError, ProcessLookupError):
                    try:
                        proc.kill()
                    except Exception:
                        pass
                    try:
                        await proc.wait()
                    except Exception:
                        pass
            if not self._stop.is_set():
                await asyncio.sleep(1)

    async def _zone_metrics_loop(self) -> None:
        """Publish zone metrics snapshot every zone_metrics_interval_secs."""
        await asyncio.sleep(self._zone_metrics_interval_secs)
        while not self._stop.is_set():
            try:
                self._zm_pub.publish_now(now=time.time())
            except Exception:
                log.exception("zone_metrics publish failed; continuing")
            await asyncio.sleep(self._zone_metrics_interval_secs)

    def _on_rtsp_reload(self, request_id: str | None) -> None:
        # SSM lookup + cap.reload + status publish — implemented when SSM client wired
        log.info("rtsp_reload request_id=%s (placeholder)", request_id)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--thing", required=True)
    ap.add_argument("--rtsp-url", required=True)
    ap.add_argument("--signaling-channel", required=True)
    ap.add_argument("--aws-region", default="ap-northeast-2")
    ap.add_argument("--model-path", default="/opt/yolo/yolo11l.pt")
    ap.add_argument("--lambda-function", default="demo-street-narrator")
    ap.add_argument("--narrative-interval-secs", type=float, default=20.0,
                    help="Seconds between periodic narrator invokes")
    ap.add_argument("--narrative-window-secs", type=float, default=5.0,
                    help="Clip window length for periodic narrative slices")
    ap.add_argument("--zones", required=False, default="",
                    help="JSON dict {zone_aware: {polygon}, ...}; empty → hardcoded trapezoid fallback")
    ap.add_argument("--line-pass", required=False, default='{"y":0.5,"direction":"horizontal"}',
                   help="JSON dict {y, direction}")
    ap.add_argument("--zone-metrics-interval-secs", default="5")
    ap.add_argument("--zone-metrics-window-secs", default="60")
    ap.add_argument("--snapshot-bucket", default="",
                    help="S3 bucket for raw-frame snapshots (admin Zone Recalibrate)")
    ap.add_argument("--snapshot-interval-secs", default="300",
                    help="seconds between raw-frame snapshot uploads")
    args = ap.parse_args()

    analyzer = StreetAnalyzer(args)
    loop = asyncio.new_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, analyzer._stop.set)
    try:
        loop.run_until_complete(analyzer.run())
    finally:
        analyzer.cap.close()


if __name__ == "__main__":
    main()
