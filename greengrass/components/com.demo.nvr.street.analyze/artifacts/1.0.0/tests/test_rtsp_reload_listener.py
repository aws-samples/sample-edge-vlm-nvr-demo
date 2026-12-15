from unittest.mock import MagicMock
from rtsp_reload_listener import RtspReloadListener


def test_listener_invokes_callback_on_matching_role():
    callback = MagicMock()
    listener = RtspReloadListener(thing="nvr-live", role="street", on_reload=callback)
    listener._handle_message({"role": "street", "request_id": "r1"})
    callback.assert_called_once_with(request_id="r1")


def test_listener_ignores_other_role():
    callback = MagicMock()
    listener = RtspReloadListener(thing="nvr-live", role="street", on_reload=callback)
    listener._handle_message({"role": "booth", "request_id": "r2"})
    callback.assert_not_called()


def test_listener_topic_is_thing_scoped():
    listener = RtspReloadListener(thing="nvr-live", role="street", on_reload=lambda **kw: None)
    assert listener.topic == "demo/nvr-live/cmd/rtsp_reload"
