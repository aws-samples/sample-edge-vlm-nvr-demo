"""Unit tests for MultiCameraProducer._build_pipeline_desc (booth-only).

These don't start GStreamer — they only verify the string we pass to
Gst.parse_launch contains the required kvssink iot-certificate property
and does NOT contain the removed IPC/JPEG branch elements.
"""
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

# stub gi so imports don't explode on hosts without gstreamer python bindings
gi_stub = types.ModuleType("gi")
gi_stub.require_version = lambda *_a, **_kw: None
sys.modules.setdefault("gi", gi_stub)
gi_repo = types.ModuleType("gi.repository")
gi_repo.Gst = types.SimpleNamespace(
    init=lambda *_a, **_kw: None,
    State=types.SimpleNamespace(PLAYING=None, NULL=None),
    MessageType=types.SimpleNamespace(EOS="eos", ERROR="error"),
    FlowReturn=types.SimpleNamespace(OK="ok"),
    parse_launch=lambda _desc: None,
)
gi_repo.GLib = types.SimpleNamespace(MainLoop=lambda: None, timeout_add_seconds=lambda *a, **k: None)
sys.modules.setdefault("gi.repository", gi_repo)

from kvs_frame_producer import MultiCameraProducer  # noqa: E402


def _make_producer() -> MultiCameraProducer:
    cameras = [
        {
            "camera_id": "demo-booth-table",
            "rtsp_url": "rtsp://10.0.0.20:8554/table",
            "stream_name": "demo-booth-table",
        }
    ]
    iot_cfg = {
        "endpoint": "example.credentials.iot.ap-northeast-2.amazonaws.com",
        "thing_name": "nvr-01",
        "role_alias": "demo-nvr-kvs-streamer-alias",
        "cert_path": "/greengrass/v2/thingCert.crt",
        "key_path": "/greengrass/v2/privKey.key",
        "ca_path": "/greengrass/v2/rootCA.pem",
    }
    return MultiCameraProducer(cameras=cameras, region="ap-northeast-2", iot=iot_cfg)


def test_pipeline_includes_iot_certificate():
    desc = _make_producer()._build_pipeline_desc()
    assert "iot-certificate=" in desc
    for key in ("endpoint=", "cert-path=", "key-path=", "ca-path=",
                "role-aliases=", "iot-thing-name="):
        assert key in desc, f"iot-certificate missing {key}"
    assert "credential-path" not in desc
    assert "/tmp/kvs-credentials" not in desc  # nosec B108  -- asserting the literal is ABSENT from output


def test_pipeline_uses_thing_and_role_alias_values():
    desc = _make_producer()._build_pipeline_desc()
    assert "role-aliases=demo-nvr-kvs-streamer-alias" in desc
    assert "iot-thing-name=nvr-01" in desc
    assert "endpoint=example.credentials.iot.ap-northeast-2.amazonaws.com" in desc


def test_pipeline_has_no_ipc_jpeg_branch():
    """tee/avdec_h264/videorate/jpegenc/appsink branch must be removed."""
    desc = _make_producer()._build_pipeline_desc()
    for forbidden in ("tee", "appsink", "jpegenc", "videorate", "avdec_h264"):
        assert forbidden not in desc, f"forbidden element {forbidden!r} still in pipeline"


def test_pipeline_uses_kvssink_only():
    desc = _make_producer()._build_pipeline_desc()
    # Single kvssink branch per camera.
    assert "kvssink" in desc
    assert "rtspsrc" in desc
    assert "h264parse" in desc


def test_init_rejects_missing_iot_keys():
    import pytest
    cameras = [
        {
            "camera_id": "c",
            "rtsp_url": "rtsp://x",
            "stream_name": "s",
        }
    ]
    # missing thing_name and cert_path
    incomplete = {
        "endpoint": "E",
        "role_alias": "R",
        "key_path": "K",
        "ca_path": "A",
    }
    with pytest.raises(ValueError) as exc:
        MultiCameraProducer(cameras=cameras, region="r", iot=incomplete)
    msg = str(exc.value)
    assert "thing_name" in msg
    assert "cert_path" in msg


def test_init_rejects_empty_string_iot_values():
    import pytest
    cameras = [
        {
            "camera_id": "c",
            "rtsp_url": "rtsp://x",
            "stream_name": "s",
        }
    ]
    # all keys present but endpoint is empty — simulates unmerged recipe defaults
    with_empty = {
        "endpoint": "",
        "thing_name": "T",
        "role_alias": "R",
        "cert_path": "C",
        "key_path": "K",
        "ca_path": "A",
    }
    with pytest.raises(ValueError) as exc:
        MultiCameraProducer(cameras=cameras, region="r", iot=with_empty)
    assert "endpoint" in str(exc.value)
