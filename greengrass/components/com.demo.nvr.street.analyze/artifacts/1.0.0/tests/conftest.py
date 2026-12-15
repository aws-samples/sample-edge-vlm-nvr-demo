"""Test fixtures and stubs for rtsp_capture tests."""
import sys
import types

# Stub cv2 module for test environment
if "cv2" not in sys.modules:
    cv2 = types.ModuleType("cv2")
    cv2.VideoCapture = lambda *a, **kw: None
    cv2.CAP_FFMPEG = 1900
    cv2.COLOR_BGR2RGB = 4
    cv2.cvtColor = lambda img, code: img
    sys.modules["cv2"] = cv2

# Stub numpy for test environment
if "numpy" not in sys.modules:
    numpy = types.ModuleType("numpy")

    class ndarray:
        def __init__(self, shape, dtype=None):
            self.shape = shape
            self.dtype = dtype

    def zeros(shape, dtype=None):
        return ndarray(shape, dtype)

    def ones(shape, dtype=None):
        return ndarray(shape, dtype)

    numpy.ndarray = ndarray
    numpy.zeros = zeros
    numpy.ones = ones
    numpy.uint8 = "uint8"
    sys.modules["numpy"] = numpy

# Stub boto3 for test environment
if "boto3" not in sys.modules:
    boto3 = types.ModuleType("boto3")
    boto3.client = lambda *a, **kw: type("Client", (), {})()
    boto3_session = types.ModuleType("boto3.session")
    boto3_session.Session = type("Session", (), {})
    sys.modules["boto3"] = boto3
    sys.modules["boto3.session"] = boto3_session

# Stub botocore for test environment
if "botocore.auth" not in sys.modules:
    botocore = types.ModuleType("botocore")
    botocore_auth = types.ModuleType("botocore.auth")
    botocore_auth.SigV4QueryAuth = type("SigV4QueryAuth", (), {})
    botocore_awsrequest = types.ModuleType("botocore.awsrequest")
    botocore_awsrequest.AWSRequest = type("AWSRequest", (), {})
    botocore_credentials = types.ModuleType("botocore.credentials")
    botocore_credentials.Credentials = type("Credentials", (), {})
    botocore_config = types.ModuleType("botocore.config")

    class _Config:
        def __init__(self, *a, **kw):
            pass

    botocore_config.Config = _Config
    sys.modules["botocore"] = botocore
    sys.modules["botocore.auth"] = botocore_auth
    sys.modules["botocore.awsrequest"] = botocore_awsrequest
    sys.modules["botocore.credentials"] = botocore_credentials
    sys.modules["botocore.config"] = botocore_config

# Stub aiortc for test environment
if "aiortc" not in sys.modules:
    aiortc = types.ModuleType("aiortc")
    aiortc.RTCConfiguration = type("RTCConfiguration", (), {})
    aiortc.RTCIceServer = type("RTCIceServer", (), {})
    aiortc.RTCPeerConnection = type("RTCPeerConnection", (), {})
    aiortc.RTCSessionDescription = type("RTCSessionDescription", (), {})
    aiortc.VideoStreamTrack = type("VideoStreamTrack", (), {"kind": "video"})
    sys.modules["aiortc"] = aiortc

    aiortc_sdp = types.ModuleType("aiortc.sdp")
    aiortc_sdp.candidate_from_sdp = lambda x: type("Candidate", (), {})()
    sys.modules["aiortc.sdp"] = aiortc_sdp

# Stub av (PyAV) for test environment
if "av" not in sys.modules:
    av = types.ModuleType("av")

    class VideoFrame:
        @staticmethod
        def from_ndarray(arr, format=None):
            frame = type("VideoFrame", (), {})()
            frame.pts = 0
            frame.time_base = None
            return frame

    av.VideoFrame = VideoFrame
    sys.modules["av"] = av

# Stub websockets for test environment
if "websockets" not in sys.modules:
    websockets = types.ModuleType("websockets")
    websockets.connect = lambda *a, **kw: None
    sys.modules["websockets"] = websockets
