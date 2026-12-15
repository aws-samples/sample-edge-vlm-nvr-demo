from unittest.mock import MagicMock, patch
import numpy as np

from rtsp_capture import RtspCapture


@patch("rtsp_capture.cv2")
def test_capture_yields_frames(mock_cv2):
    fake_cap = MagicMock()
    fake_cap.isOpened.return_value = True
    fake_cap.read.side_effect = [
        (True, np.zeros((720, 1280, 3), dtype=np.uint8)),
        (True, np.ones((720, 1280, 3), dtype=np.uint8)),
        (False, None),    # eof
    ]
    mock_cv2.VideoCapture.return_value = fake_cap
    cap = RtspCapture("rtsp://localhost:8554/test")
    frames = list(cap)
    assert len(frames) == 2
    cap.close()
    fake_cap.release.assert_called()


@patch("rtsp_capture.cv2")
def test_close_releases_capture(mock_cv2):
    fake_cap = MagicMock()
    fake_cap.isOpened.return_value = True
    mock_cv2.VideoCapture.return_value = fake_cap
    cap = RtspCapture("rtsp://x")
    cap.close()
    fake_cap.release.assert_called_once()


@patch("rtsp_capture.cv2")
def test_reload_swaps_url_and_reopens(mock_cv2):
    fake_cap1 = MagicMock(isOpened=lambda: True)
    fake_cap2 = MagicMock(isOpened=lambda: True)
    mock_cv2.VideoCapture.side_effect = [fake_cap1, fake_cap2]
    cap = RtspCapture("rtsp://old")
    cap.reload("rtsp://new")
    fake_cap1.release.assert_called()
    assert cap.url == "rtsp://new"
