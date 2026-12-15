#!/usr/bin/env python3
"""
KVS Producer — booth-only RTSP → KVS streaming.

복수 부스 카메라 지원: --cameras JSON 으로 다중 RTSP 스트림을 한 프로세스에서
병렬 처리한다. GStreamer pipeline 한 개 안에 카메라마다
`rtspsrc → rtph264depay → h264parse → kvssink` 브랜치를 만든다.

설계 노트:
- 1fps JPEG IPC 발행 브랜치 제거 (tee/avdec_h264/videorate/jpegenc/appsink).
- street.* 컴포넌트들이 RTSP 를 cv2/ffmpeg 로 직접 읽기 때문에 더 이상
  IPC frame topic 이 필요 없음.
- accessControl(pubsub PublishToTopic) 도 recipe 에서 제거됨.

예시 입력:
    --cameras '[
      {"camera_id":"demo-booth-table","rtsp_url":"rtsp://10.0.0.20:8554/table","stream_name":"demo-booth-table"}
    ]'

하위호환: --stream-name / --rtsp-url / --camera-id 인자도 받는다 (단일 카메라 모드).
"""
import argparse
import json
import logging
import re
import signal

import gi
gi.require_version("Gst", "1.0")
from gi.repository import Gst, GLib

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def _safe_name(value: str) -> str:
    """GStreamer element 이름에 안전한 형태로 변환."""
    return re.sub(r"[^a-zA-Z0-9_]", "_", value)


class MultiCameraProducer:
    def __init__(self, cameras: list[dict], region: str, iot: dict):
        required = ("endpoint", "thing_name", "role_alias",
                    "cert_path", "key_path", "ca_path")
        missing = [k for k in required if not iot.get(k)]
        if missing:
            raise ValueError(f"iot config missing keys: {missing}")
        self.iot = iot
        self.cameras = cameras
        self.region = region

        self.pipeline = None
        self.loop = None

    def _build_pipeline_desc(self) -> str:
        parts = []
        for cam in self.cameras:
            suffix = _safe_name(cam["camera_id"])
            kvs_queue = f"q_kvs_{suffix}"
            rtsp_name = f"rtsp_{suffix}"
            parts.append(
                f"rtspsrc name={rtsp_name} location={cam['rtsp_url']} "
                f"short-header=TRUE protocols=tcp latency=200 do-retransmission=false "
                # config-interval=-1 → 매 IDR(키프레임) 앞에 SPS/PPS 재삽입.
                # kvssink 가 뒤늦게 연결되어도 다음 키프레임에서 영속화 시작.
                f"! rtph264depay ! h264parse config-interval=-1 "
                # KVS 단일 브랜치 (tee + IPC 브랜치 없음).
                # leaky=no + 큰 byte 버퍼 — 키프레임을 절대 놓치지 않도록.
                # 네트워크 jitter 있어도 kvssink 자체가 storage-size(128MB)로 흡수.
                f"! queue name={kvs_queue} "
                f"     max-size-buffers=0 max-size-bytes=10485760 max-size-time=0 leaky=no "
                f"! video/x-h264,stream-format=avc,alignment=au "
                f"! kvssink stream-name={cam['stream_name']} "
                f"     storage-size=128 fragment-duration=1000 avg-bandwidth-bps=4194304 "
                f"     aws-region={self.region} "
                f"     iot-certificate=\"iot-certificate,"
                f"endpoint={self.iot['endpoint']},"
                f"cert-path={self.iot['cert_path']},"
                f"key-path={self.iot['key_path']},"
                f"ca-path={self.iot['ca_path']},"
                f"role-aliases={self.iot['role_alias']},"
                f"iot-thing-name={self.iot['thing_name']}\""
            )
        return " ".join(parts)

    def run(self):
        Gst.init(None)

        pipeline_desc = self._build_pipeline_desc()
        log.info("GStreamer pipeline: %s", pipeline_desc)
        self.pipeline = Gst.parse_launch(pipeline_desc)

        bus = self.pipeline.get_bus()
        bus.add_signal_watch()

        self.loop = GLib.MainLoop()

        def on_message(bus, msg):
            if msg.type == Gst.MessageType.EOS:
                log.warning("Pipeline EOS")
                self.loop.quit()
            elif msg.type == Gst.MessageType.ERROR:
                err, debug = msg.parse_error()
                src = msg.src.get_name() if msg.src else "?"
                log.error("GStreamer error from %s: %s | %s", src, err, debug)
                self.loop.quit()

        bus.connect("message", on_message)

        def _stop(sig, _frame):
            log.info("Signal %s received, stopping...", sig)
            self.loop.quit()

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)

        self.pipeline.set_state(Gst.State.PLAYING)
        log.info("Pipeline playing (%d cameras)", len(self.cameras))

        try:
            self.loop.run()
        finally:
            self.pipeline.set_state(Gst.State.NULL)
            log.info("Pipeline stopped")


def _load_cameras(args) -> list[dict]:
    """`--cameras` JSON (권장) 또는 단일 카메라 인자 → normalised 리스트."""
    if args.cameras:
        raw = json.loads(args.cameras)
        if not isinstance(raw, list) or not raw:
            raise ValueError("--cameras must be a non-empty JSON array")
        cameras = []
        for entry in raw:
            camera_id = entry["camera_id"]
            cameras.append({
                "camera_id": camera_id,
                "rtsp_url": entry["rtsp_url"],
                "stream_name": entry.get("stream_name", camera_id),
            })
        return cameras
    # single camera fallback
    if not (args.stream_name and args.rtsp_url and args.camera_id):
        raise ValueError(
            "provide --cameras JSON, or all of --stream-name/--rtsp-url/--camera-id"
        )
    return [{
        "camera_id": args.camera_id,
        "rtsp_url": args.rtsp_url,
        "stream_name": args.stream_name,
    }]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cameras", help="JSON array: [{camera_id,rtsp_url,stream_name?}]")
    parser.add_argument("--stream-name")
    parser.add_argument("--rtsp-url")
    parser.add_argument("--camera-id")
    parser.add_argument("--region", default="ap-northeast-2")
    parser.add_argument("--iot-endpoint", required=True,
                        help="IoT credentials endpoint (credentials.iot.<region>.amazonaws.com)")
    parser.add_argument("--iot-thing-name", required=True)
    parser.add_argument("--iot-role-alias", required=True)
    parser.add_argument("--iot-cert-path", required=True)
    parser.add_argument("--iot-key-path", required=True)
    parser.add_argument("--iot-ca-path", required=True)
    args = parser.parse_args()
    cameras = _load_cameras(args)
    iot_cfg = {
        "endpoint": args.iot_endpoint,
        "thing_name": args.iot_thing_name,
        "role_alias": args.iot_role_alias,
        "cert_path": args.iot_cert_path,
        "key_path": args.iot_key_path,
        "ca_path": args.iot_ca_path,
    }
    MultiCameraProducer(cameras, args.region, iot_cfg).run()


if __name__ == "__main__":
    main()
