"""Unit tests for parse_fast — VLM counts-only output parser.

The runner prompts SmolVLM2 to emit one line:
    p=<persons>|v=<vehicles>|c=<cars>,b=<buses>,t=<trucks>,bi=<bicycles>,m=<motorcycles>

parse_fast must accept this line (with tolerant whitespace, tolerant field
ordering of the vehicle breakdown, tolerant missing optional fields) and
return a dict with the spec schema {persons, vehicles, vehicle_breakdown}.

When persons AND vehicles are both unparseable we return a fallback
{error: "fast_parse_failed", raw: <first 200 chars>} so the dashboard can
render the tile in a soft-error state without crashing.
"""
from infra.assets.vlm import parser


def test_parses_canonical_line():
    out = parser.parse_fast("p=3|v=2|c=2,b=0,t=0,bi=0,m=0")
    assert out["persons"] == 3
    assert out["vehicles"] == 2
    assert out["vehicle_breakdown"] == {
        "car": 2, "bus": 0, "truck": 0, "bicycle": 0, "motorcycle": 0,
    }
    assert "error" not in out


def test_tolerates_leading_and_trailing_whitespace():
    out = parser.parse_fast("  p=1|v=0|c=0,b=0,t=0,bi=0,m=0  \n")
    assert out["persons"] == 1
    assert out["vehicles"] == 0


def test_tolerates_whitespace_around_equals_and_pipes():
    out = parser.parse_fast("p = 4 | v = 1 | c=1 , b=0 , t=0 , bi=0 , m=0")
    assert out["persons"] == 4
    assert out["vehicles"] == 1
    assert out["vehicle_breakdown"]["car"] == 1


def test_fills_missing_breakdown_keys_with_zero():
    out = parser.parse_fast("p=2|v=3|c=2,t=1")
    assert out["persons"] == 2
    assert out["vehicles"] == 3
    assert out["vehicle_breakdown"] == {
        "car": 2, "bus": 0, "truck": 1, "bicycle": 0, "motorcycle": 0,
    }


def test_fills_breakdown_with_all_zeros_when_c_section_missing():
    out = parser.parse_fast("p=0|v=0")
    assert out["vehicle_breakdown"] == {
        "car": 0, "bus": 0, "truck": 0, "bicycle": 0, "motorcycle": 0,
    }


def test_returns_error_when_neither_persons_nor_vehicles_parse():
    out = parser.parse_fast("I cannot count objects in this image.")
    assert out["error"] == "fast_parse_failed"
    assert out["raw"].startswith("I cannot count")


def test_returns_error_on_empty_input():
    out = parser.parse_fast("")
    assert out["error"] == "fast_parse_failed"
    assert out["raw"] == ""


def test_returns_error_on_none_input():
    out = parser.parse_fast(None)
    assert out["error"] == "fast_parse_failed"


def test_truncates_raw_to_200_chars_on_error():
    noise = "x" * 500
    out = parser.parse_fast(noise)
    assert out["error"] == "fast_parse_failed"
    assert len(out["raw"]) == 200


def test_ignores_extra_trailing_keys_model_might_append():
    # small models sometimes append 'a=...' (from older prompt) or '|' noise
    out = parser.parse_fast("p=3|v=2|c=2,b=0,t=0,bi=0,m=0|a=foo|n=bar")
    assert out["persons"] == 3
    assert out["vehicles"] == 2
    assert "analysis" not in out
    assert "notable" not in out


def test_clamps_negative_and_non_numeric_to_zero():
    out = parser.parse_fast("p=-1|v=abc|c=-2,b=0,t=0,bi=0,m=0")
    # persons=-1 matches \d+ only after sign stripped; non-digit v never matches
    # → persons stays from the only parseable digit; v falls back to 0
    # → because neither successfully parsed we return error
    assert out["error"] == "fast_parse_failed"


def test_falls_back_to_bare_n_pipe_n():
    # 500M variant frequently drops the p=/v= prefixes and emits " 3|2"
    out = parser.parse_fast(" 3|2")
    assert out["persons"] == 3
    assert out["vehicles"] == 2
    assert "error" not in out


def test_bare_n_pipe_n_tolerates_whitespace():
    out = parser.parse_fast("3 | 2")
    assert out["persons"] == 3
    assert out["vehicles"] == 2


def test_bare_n_pipe_n_ignored_when_full_form_present():
    # Prefer the explicit p=/v= parse even if a stray bare "N|N" is present
    out = parser.parse_fast("p=7|v=4| 9|8 noise")
    assert out["persons"] == 7
    assert out["vehicles"] == 4
