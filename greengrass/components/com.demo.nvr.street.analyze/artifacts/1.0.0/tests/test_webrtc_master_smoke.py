"""Smoke tests for webrtc_master.py — module import and class instantiation."""
import queue


def test_webrtc_master_imports():
    """Verify module imports without errors."""
    from webrtc_master import KvsWebRtcMaster, AnnotatedFrameTrack, run_webrtc_master
    assert KvsWebRtcMaster is not None
    assert AnnotatedFrameTrack is not None
    assert run_webrtc_master is not None


def test_kvs_webrtc_master_instantiation():
    """Verify KvsWebRtcMaster can be instantiated without AWS calls."""
    from webrtc_master import KvsWebRtcMaster

    frame_queue = queue.Queue()

    # Instantiation will make boto3.client() call (stubbed in conftest)
    master = KvsWebRtcMaster(
        camera_id="test-camera",
        channel_name="test-channel",
        region="ap-northeast-2",
        frame_queue=frame_queue,
        fps=15
    )

    assert master.camera_id == "test-camera"
    assert master.channel_name == "test-channel"
    assert master.region == "ap-northeast-2"
    assert master._fps == 15


def test_annotated_frame_track_instantiation():
    """Verify AnnotatedFrameTrack can be instantiated."""
    from webrtc_master import AnnotatedFrameTrack

    frame_queue = queue.Queue()
    track = AnnotatedFrameTrack(frame_queue=frame_queue, fps=30)

    assert track.kind == "video"
    assert track._fps == 30
