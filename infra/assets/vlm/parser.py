"""Parse the VLM counts-only fast output into the dashboard schema.

Expected input format (one line, tolerant whitespace):
    p=<persons>|v=<vehicles>|c=<cars>,b=<buses>,t=<trucks>,bi=<bicycles>,m=<motorcycles>

On success returns {persons, vehicles, vehicle_breakdown}.
On failure returns {error: "fast_parse_failed", raw: <first 200 chars>}.
"""
from __future__ import annotations

import re
from typing import Any

VEHICLE_KEYS = ("car", "bus", "truck", "bicycle", "motorcycle")
MAX_RAW_LEN = 200

_BREAKDOWN_ALIASES = {
    "c": "car",
    "b": "bus",
    "t": "truck",
    "bi": "bicycle",
    "m": "motorcycle",
}

_TOP_RE = re.compile(r"\b(p|v)\s*=\s*(\d+)")
_BREAKDOWN_SECTION_RE = re.compile(r"\|\s*c\s*=.*?(?=\||$)", re.DOTALL)
_BREAKDOWN_ITEM_RE = re.compile(r"(bi|[cbtm])\s*=\s*(\d+)")
# Fallback for models (e.g. SmolVLM2-500M) that drop the p=/v= prefixes
# and emit bare "N|N" — interpret first two ints separated by '|' as
# persons and vehicles respectively.
_BARE_NN_RE = re.compile(r"(?<!\d)(\d+)\s*\|\s*(\d+)(?!\d)")


def _empty_breakdown() -> dict[str, int]:
    return {k: 0 for k in VEHICLE_KEYS}


def _fallback(raw: Any) -> dict:
    s = raw if isinstance(raw, str) else ""
    return {"error": "fast_parse_failed", "raw": s[:MAX_RAW_LEN]}


def parse_fast(raw: Any) -> dict:
    if not isinstance(raw, str) or not raw:
        return _fallback(raw)

    top: dict[str, int] = {}
    for key, val in _TOP_RE.findall(raw):
        # re \d+ never matches negatives, so values are always >= 0
        top[key] = int(val)

    if "p" not in top or "v" not in top:
        # Fallback: bare "N|N" (500M sometimes drops the p=/v= prefixes)
        bare = _BARE_NN_RE.search(raw)
        if bare is None:
            return _fallback(raw)
        top = {"p": int(bare.group(1)), "v": int(bare.group(2))}

    breakdown = _empty_breakdown()
    section_match = _BREAKDOWN_SECTION_RE.search(raw)
    if section_match is not None:
        for short, val in _BREAKDOWN_ITEM_RE.findall(section_match.group(0)):
            breakdown[_BREAKDOWN_ALIASES[short]] = int(val)

    return {
        "persons": top["p"],
        "vehicles": top["v"],
        "vehicle_breakdown": breakdown,
    }
