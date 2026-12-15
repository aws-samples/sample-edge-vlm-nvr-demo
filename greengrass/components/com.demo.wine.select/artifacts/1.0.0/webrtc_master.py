#!/usr/bin/env python3
"""
KVS WebRTC Master — YOLO annotated 프레임을 viewer로 실시간 스트리밍.

traffic_analyzer.py가 YOLO 추론 후 annotate한 BGR 프레임을 Queue로 받아
aiortc VideoStreamTrack으로 래핑해 viewer에 전송한다.
MediaPlayer(RTSP 직접 연결) 방식을 폐기 — EC2에서 카메라 내부 LAN IP 접근 불가 문제 해결.
"""
import asyncio
import base64
import json
import logging
import queue
import traceback
from fractions import Fraction

import boto3
import numpy as np
import cv2
import websockets

from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCSessionDescription,
    VideoStreamTrack,
)
from av import VideoFrame
from botocore.auth import SigV4QueryAuth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials as BotoCredentials

log = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────
# annotated 프레임 큐를 소비하는 VideoStreamTrack
# ──────────────────────────────────────────────────────────────

class AnnotatedFrameTrack(VideoStreamTrack):
    """traffic_analyzer가 넣어주는 BGR ndarray 큐를 WebRTC VideoFrame으로 변환."""

    kind = "video"

    def __init__(self, frame_queue: queue.Queue, fps: int):
        super().__init__()
        self._queue = frame_queue
        self._fps   = fps
        self._pts   = 0
        self._time_base = Fraction(1, fps)

    async def recv(self):
        loop = asyncio.get_event_loop()
        # 큐에서 프레임이 올 때까지 블로킹 (executor로 스레드 안전하게)
        frame_bgr = await loop.run_in_executor(None, self._get_frame)

        # BGR → RGB → VideoFrame
        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        av_frame  = VideoFrame.from_ndarray(frame_rgb, format="rgb24")
        av_frame.pts       = self._pts
        av_frame.time_base = self._time_base
        self._pts += 1
        return av_frame

    def _get_frame(self) -> np.ndarray:
        while True:
            try:
                return self._queue.get(timeout=1.0)
            except queue.Empty:
                continue


# ──────────────────────────────────────────────────────────────
# SigV4 서명 WebSocket URL 생성
# ──────────────────────────────────────────────────────────────

_WSS_SIGN_EXPIRES   = 3600   # SigV4 서명 유효기간 (초) — EC2 임시 자격증명 교체 주기보다 넉넉히
_WSS_RENEW_INTERVAL = 50 * 60  # 50분마다 자격증명·서명 갱신 후 시그널링 WebSocket 재연결

def _build_wss_url(endpoint: str, channel_arn: str, region: str, credentials) -> str:
    from urllib.parse import urlencode
    if isinstance(credentials, dict):
        creds = BotoCredentials(
            access_key=credentials["AccessKeyId"],
            secret_key=credentials["SecretAccessKey"],
            token=credentials.get("SessionToken"),
        )
    else:
        creds = credentials
    url = f"{endpoint}?{urlencode({'X-Amz-ChannelARN': channel_arn})}"
    request = AWSRequest(method="GET", url=url)
    auth = SigV4QueryAuth(creds, "kinesisvideo", region, expires=_WSS_SIGN_EXPIRES)
    auth.add_auth(request)
    return request.url


# ──────────────────────────────────────────────────────────────
# WebRTC Master
# ──────────────────────────────────────────────────────────────

class KvsWebRtcMaster:
    def __init__(self, camera_id: str, channel_name: str, region: str,
                 frame_queue: queue.Queue, fps: int):
        self.camera_id    = camera_id
        self.channel_name = channel_name
        self.region       = region
        self._frame_queue = frame_queue
        self._fps         = fps

        # pin retries=0 — default legacy retry burns 5 half-open
        # sockets per failed call; the 50-min reconnect cycle accumulated
        # them until ulimit (8192) was exhausted on nvr-recorded.
        from botocore.config import Config
        cfg = Config(region_name=region, read_timeout=10, connect_timeout=5,
                     retries={"max_attempts": 0})
        self.kvs  = boto3.client("kinesisvideo", config=cfg)
        # ICE-server signaling clients are endpoint-scoped. Cache by
        # endpoint URL so the 50-min renew loop reuses one urllib3 pool
        # instead of leaving a fresh boto3 client (and its sockets)
        # uncollected per cycle.
        self._signaling_cfg = cfg
        self._signaling_clients: dict = {}
        self._pcs: dict = {}
        # 모든 viewer가 공유하는 단일 트랙 인스턴스
        self._track = AnnotatedFrameTrack(frame_queue, fps)

    def _get_credentials(self):
        session = boto3.session.Session()
        creds = session.get_credentials().get_frozen_credentials()
        return {
            "AccessKeyId":     creds.access_key,
            "SecretAccessKey": creds.secret_key,
            "SessionToken":    creds.token,
        }

    def _get_channel_arn(self) -> str:
        try:
            resp = self.kvs.describe_signaling_channel(ChannelName=self.channel_name)
            return resp["ChannelInfo"]["ChannelARN"]
        except self.kvs.exceptions.ResourceNotFoundException:
            log.info("Signaling channel '%s' not found — creating...", self.channel_name)
            resp = self.kvs.create_signaling_channel(
                ChannelName=self.channel_name,
                ChannelType="SINGLE_MASTER",
                SingleMasterConfiguration={"MessageTtlSeconds": 60},
            )
            arn = resp["ChannelARN"]
            log.info("Signaling channel created: %s", arn)
            return arn

    def _get_signaling_endpoints(self, channel_arn: str) -> dict:
        resp = self.kvs.get_signaling_channel_endpoint(
            ChannelARN=channel_arn,
            SingleMasterChannelEndpointConfiguration={
                "Protocols": ["WSS", "HTTPS"],
                "Role": "MASTER",
            },
        )
        return {ep["Protocol"]: ep["ResourceEndpoint"]
                for ep in resp["ResourceEndpointList"]}

    def _get_ice_servers(self, channel_arn: str, https_endpoint: str) -> list:
        signaling = self._signaling_clients.get(https_endpoint)
        if signaling is None:
            signaling = boto3.client(
                "kinesis-video-signaling",
                endpoint_url=https_endpoint,
                config=self._signaling_cfg,
            )
            self._signaling_clients[https_endpoint] = signaling
        resp = signaling.get_ice_server_config(ChannelARN=channel_arn, ClientId="MASTER")
        servers = [RTCIceServer(
            urls=[f"stun:stun.kinesisvideo.{self.region}.amazonaws.com:443"]
        )]
        for s in resp.get("IceServerList", []):
            servers.append(RTCIceServer(
                urls=s["Uris"],
                username=s.get("Username"),
                credential=s.get("Password"),
            ))
        return servers

    @staticmethod
    def _encode_msg(action: str, payload: dict, client_id: str) -> str:
        return json.dumps({
            "action":            action,
            "messagePayload":    base64.b64encode(json.dumps(payload).encode()).decode(),
            "recipientClientId": client_id,
        })

    @staticmethod
    def _decode_msg(raw) -> tuple:
        # KVS는 가끔 bytes 또는 비-JSON 컨트롤 메시지를 보냄
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        msg       = json.loads(raw)
        action    = msg.get("messageType", "")
        client_id = msg.get("senderClientId", "")
        payload   = json.loads(base64.b64decode(msg.get("messagePayload", "e30=")))
        return action, payload, client_id

    async def _handle_offer(self, payload: dict, client_id: str,
                            ice_servers: list, websocket):
        config = RTCConfiguration(iceServers=ice_servers)
        pc = RTCPeerConnection(configuration=config)
        self._pcs[client_id] = pc

        @pc.on("connectionstatechange")  # nosemgrep -- registered @pc.on() callback; intentional closure, not unused
        async def on_state():  # nosemgrep -- registered as an @pc.on("connectionstatechange") callback
            log.info("PC[%s] state=%s", client_id, pc.connectionState)
            if pc.connectionState in ("failed", "closed"):
                self._pcs.pop(client_id, None)

        @pc.on("icecandidate")  # nosemgrep -- registered @pc.on() callback; intentional closure, not unused
        async def on_ice(candidate):  # nosemgrep -- registered as an @pc.on("icecandidate") callback
            if candidate:
                await websocket.send(self._encode_msg(
                    "ICE_CANDIDATE",
                    {"candidate": candidate.candidate,
                     "sdpMid": candidate.sdpMid,
                     "sdpMLineIndex": candidate.sdpMLineIndex},
                    client_id,
                ))

        # annotated 프레임 트랙 추가 (모든 viewer가 동일 트랙 공유)
        pc.addTrack(self._track)

        await pc.setRemoteDescription(
            RTCSessionDescription(sdp=payload["sdp"], type=payload["type"])
        )
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)

        await websocket.send(self._encode_msg(
            "SDP_ANSWER",
            {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type},
            client_id,
        ))
        log.info("SDP Answer sent to viewer=%s", client_id)

    async def _handle_candidate(self, payload: dict, client_id: str):
        pc = self._pcs.get(client_id)
        if pc is None:
            return
        candidate_str = payload.get("candidate", "")
        if not candidate_str:
            return
        from aiortc.sdp import candidate_from_sdp
        sdp_line = candidate_str
        if sdp_line.startswith("candidate:"):
            sdp_line = sdp_line[len("candidate:"):]
        try:
            candidate = candidate_from_sdp(sdp_line)
            candidate.sdpMid        = payload.get("sdpMid")
            candidate.sdpMLineIndex = payload.get("sdpMLineIndex")
            await pc.addIceCandidate(candidate)
        except Exception:
            log.warning("ICE candidate parse error (ignored): %s", candidate_str[:80])

    async def _signaling_loop(self, wss_url: str, ice_servers: list):
        """시그널링 WebSocket을 열고 _WSS_RENEW_INTERVAL 후 정상 종료를 반환한다.

        자격증명 만료 전에 run_async()가 새 URL로 재연결하도록 설계.
        에러 발생 시 즉시 반환해 run_async()가 재연결.
        """
        log.info("Connecting to KVS signaling: %s", wss_url[:80] + "...")
        async with websockets.connect(wss_url, ping_interval=10, ping_timeout=20) as ws:
            log.info("Signaling WebSocket connected (renew in %dm)", _WSS_RENEW_INTERVAL // 60)
            renew_at = asyncio.get_event_loop().time() + _WSS_RENEW_INTERVAL
            while True:
                # renew 시점이 됐으면 루프 탈출 → run_async()가 새 자격증명으로 재연결
                remaining = renew_at - asyncio.get_event_loop().time()
                if remaining <= 0:
                    log.info("Signaling WSS renew interval reached — reconnecting with fresh credentials")
                    return

                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 30))
                except asyncio.TimeoutError:
                    continue  # 타임아웃은 정상 — renew 체크 후 계속

                try:
                    action, payload, client_id = self._decode_msg(raw)
                    log.debug("Signaling msg: action=%s client=%s", action, client_id)
                    if action == "SDP_OFFER":
                        asyncio.ensure_future(
                            self._handle_offer(payload, client_id, ice_servers, ws)
                        )
                    elif action == "ICE_CANDIDATE":
                        asyncio.ensure_future(
                            self._handle_candidate(payload, client_id)
                        )
                except (json.JSONDecodeError, KeyError):
                    pass
                except Exception:
                    log.error("Signaling handler error:\n%s", traceback.format_exc())

    async def run_async(self):
        while True:
            try:
                creds       = self._get_credentials()
                channel_arn = self._get_channel_arn()
                endpoints   = self._get_signaling_endpoints(channel_arn)
                wss_ep      = endpoints["WSS"]
                https_ep    = endpoints.get("HTTPS", "")
                ice_servers = self._get_ice_servers(channel_arn, https_ep)
                wss_url     = _build_wss_url(wss_ep, channel_arn, self.region, creds)
                await self._signaling_loop(wss_url, ice_servers)
                # _signaling_loop이 정상 반환(갱신 주기 도달) → 즉시 재연결
            except Exception:
                log.error("WebRTC master error — reconnecting in 5s:\n%s",
                          traceback.format_exc())
                await asyncio.sleep(5)


# ──────────────────────────────────────────────────────────────
# 외부 진입점
# ──────────────────────────────────────────────────────────────

def run_webrtc_master(camera_id: str, channel_name: str, region: str,
                      frame_queue: queue.Queue, fps: int):
    master = KvsWebRtcMaster(camera_id, channel_name, region, frame_queue, fps)
    loop   = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(master.run_async())
    finally:
        loop.close()
