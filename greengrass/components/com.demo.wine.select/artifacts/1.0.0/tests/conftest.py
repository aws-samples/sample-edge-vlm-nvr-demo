"""Stub heavy runtime deps (GPU/YOLO/RTSP/IPC) so wine_select.py imports
cleanly and its pure logic — geometry, engagement state machine, MP4 atom
parser, movement detection — can be unit-tested on any machine."""
import sys
import types


def _stub_module(name: str, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules[name] = mod
    return mod


if "cv2" not in sys.modules:
    cv2 = _stub_module("cv2")
    cv2.COLOR_BGR2RGB = 0
    cv2.CAP_PROP_BUFFERSIZE = 0
    cv2.FONT_HERSHEY_SIMPLEX = 0
    cv2.LINE_AA = 16
    cv2.VideoCapture = lambda *a, **k: None
    cv2.cvtColor = lambda *a, **k: None
    cv2.rectangle = lambda *a, **k: None
    cv2.putText = lambda *a, **k: None
    cv2.getTextSize = lambda *a, **k: ((10, 10), 1)

if "numpy" not in sys.modules:
    numpy = _stub_module("numpy")

    class _NdArray:  # annotation target only
        pass

    numpy.ndarray = _NdArray

if "PIL" not in sys.modules:
    pil = _stub_module("PIL")
    pil_image = _stub_module("PIL.Image")
    pil_image.fromarray = lambda *a, **k: None
    pil.Image = pil_image

if "ultralytics" not in sys.modules:
    ultralytics = _stub_module("ultralytics")

    class _StubYOLO:
        def __init__(self, *a, **k):
            self.names = {}

        def to(self, *a, **k):
            return self

        def __call__(self, *a, **k):
            return []

    ultralytics.YOLO = _StubYOLO

if "boto3" not in sys.modules:
    boto3 = _stub_module("boto3")
    boto3.client = lambda *a, **k: None

if "awsiot" not in sys.modules:
    _stub_module("awsiot")
    _stub_module("awsiot.greengrasscoreipc")
    ipc_v2 = _stub_module("awsiot.greengrasscoreipc.clientv2")

    class _StubIPC:
        def __init__(self, *a, **k):
            pass

    ipc_v2.GreengrassCoreIPCClientV2 = _StubIPC
