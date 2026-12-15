"""Lambda entry + agent for the booth wine sommelier flow.

Two invocation paths are supported:

  1. **Direct invoke (primary, since wine.select v1.2.0):**
     Edge component slices its in-RAM 10s [T-5, T+5] MP4 ring buffer at
     T+10 and calls this Lambda via boto3 lambda.invoke. Event payload
     carries `clip_b64` + `clip_start` + `clip_end` plus the wine_moved
     metadata. No KVS GetMedia in this path.

  2. **IoT Topic Rule fallback (legacy):**
     Triggered by demo/nvr/booth-bar-{BOOTH_ENV}/event with
     event_type='wine_moved'. Fetches a 10s clip from KVS centered on
     detected_at ([T-5, T+5], memory only, C-01) and remuxes MKV→MP4 via
     ffmpeg layer. Used when `clip_b64` is absent.

Both paths converge at Pegasus analyze, then publish:

  - demo/{BOOTH_ENV}/booth/agent_timeline    (5-step trace)
  - demo/{BOOTH_ENV}/booth/guide_card        (visitor-facing 4-line card,
                                              now also carries clip_start/end)
  - demo/{BOOTH_ENV}/booth/staff_notification (staff-facing alert, omitted if
                                                low_confidence)

DDB rows in demo-booth-interactions-{BOOTH_ENV} (PK=interaction_id):
  - cycle row    (interaction_id=cycle_id, sk='cycle', ttl=30s)  written by _claim_cycle
  - interaction  (interaction_id=uuid4(), status=completed|skipped, ttl=30d)

5-step flow per spec §4.6: detect → observe → fetch_clip → analyze → notify.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from typing import Any
from uuid import uuid4

import botocore.exceptions

import prompts as prompt_templates

log = logging.getLogger(__name__)
log.setLevel(logging.INFO)

INTERACTIONS_TABLE_NAME = os.environ.get(
    "INTERACTIONS_TABLE_NAME",
    "demo-booth-interactions",
)
KVS_STREAM_NAME = os.environ.get(
    "KVS_STREAM_NAME",
    f"demo-booth-bar-{os.environ.get('BOOTH_ENV', 'recorded')}",
)
LOW_CONFIDENCE_THRESHOLD = float(os.environ.get("BOOTH_LOW_CONFIDENCE_THRESHOLD", "0.3"))
CYCLE_TTL_SECONDS = int(os.environ.get("BOOTH_CYCLE_TTL_SECONDS", "30"))


def _topic_prefix(thing: str = "nvr-recorded") -> str:
    """Evaluated at call time so tests can pass the thing parameter.

    `thing` comes from payload["thing"] (e.g., "nvr-live", "nvr-recorded").
    Topics will be published to demo/{thing}/booth/*.
    """
    return f"demo/{thing}/booth"


def _fallback_payload() -> dict:
    return {
        "situation": "분석 불가",
        "behavior": "Pegasus 응답 파싱 실패",
        "picked_wine": "unknown",
        "engagement": "leave",
        "estimate": "확인 필요",
        "action": "수동 확인 권장",
        "urgency": "low",
        "confidence": 0.0,
        "fallback": True,
    }


def _extract_json_block(text: str) -> dict | None:
    """Best-effort JSON extraction. Accepts bare JSON or fenced ```...``` blocks."""
    s = (text or "").strip()
    if s.startswith("```"):
        s = s.strip("`")
        if s.lower().startswith("json"):
            s = s[4:].strip()
    try:
        v = json.loads(s)
        return v if isinstance(v, dict) else None
    except json.JSONDecodeError:
        pass
    # find outermost { ... }
    depth = 0
    start = -1
    for i, ch in enumerate(s):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    return json.loads(s[start : i + 1])
                except json.JSONDecodeError:
                    pass
                break
    return None


def parse_pegasus_output(raw: str) -> dict:
    """Normalise Pegasus output into the canonical 8-field analysis dict
    plus a `fallback: bool` flag.

    Backward-compat: pre-2026-05 prompts didn't include picked_wine /
    engagement. If those keys are missing we fill them with safe defaults
    rather than falling back, so a partial response still ships a usable
    card. Truly unparseable / no-content output goes through fallback.
    """
    parsed = _extract_json_block(raw)
    # Required pre-existing keys — without these we can't render anything
    # meaningful, so fall back.
    required = ("situation", "behavior", "estimate", "action",
                "urgency", "confidence")
    if not parsed or not all(k in parsed for k in required):
        return _fallback_payload()
    urgency = parsed.get("urgency", "low")
    if urgency not in prompt_templates.ALLOWED_URGENCY:
        urgency = "low"
    picked_wine = parsed.get("picked_wine", "unknown")
    if picked_wine not in prompt_templates.ALLOWED_PICKED_WINE:
        picked_wine = "unknown"
    engagement = parsed.get("engagement", "leave")
    if engagement not in prompt_templates.ALLOWED_ENGAGEMENT:
        engagement = "leave"
    try:
        confidence = float(parsed.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    return {
        "situation": str(parsed["situation"])[:60],
        "behavior": str(parsed["behavior"])[:80],
        "picked_wine": picked_wine,
        "engagement": engagement,
        "estimate": str(parsed["estimate"])[:40],
        "action": str(parsed["action"])[:60],
        "urgency": urgency,
        "confidence": confidence,
        "fallback": False,
    }


def build_guide_card(
    analysis: dict, *, captured_at: str,
    still_moving: bool | None = None,
    clip_start: str | None = None,
    clip_end:   str | None = None,
) -> dict:
    """Visitor-facing 4-line card (publishes to demo/{env}/booth/guide_card).

    `still_moving` is forwarded from the wine.select edge payload so the
    dashboard can render a muted tone for low-engagement (still_moving=False)
    cycles. Omitted when None for backward compat with pre-1.1.5 callers.

    `clip_start` / `clip_end` carry the [T-5, T+5] window from the edge
    ringbuffer through to the dashboard, so the UI can label which 10-second
    slice was analysed. Both omitted when None for backward compat.
    """
    picked_wine = analysis.get("picked_wine", "unknown")
    engagement = analysis.get("engagement", "leave")
    card = {
        "display_id": str(uuid4()),
        "captured_at": captured_at,
        "situation": analysis["situation"],
        "behavior": analysis["behavior"],
        "picked_wine": picked_wine,
        "engagement": engagement,
        "estimate": analysis["estimate"],
        "action": analysis["action"],
        "urgency": analysis["urgency"],
        "confidence": analysis["confidence"],
        "fallback": analysis.get("fallback", False),
    }
    # Attach the catalogue entry for the picked wine so the dashboard can
    # render a "Sylvain Pataille Marsannay 2023 (검은색 실링)" chip without
    # carrying the constants on the frontend. None when picked is "none"
    # or "unknown" — modal degrades gracefully.
    catalog = prompt_templates.WINE_CATALOG.get(picked_wine)
    if catalog:
        card["picked_wine_meta"] = catalog
    if still_moving is not None:
        card["still_moving"] = bool(still_moving)
    if clip_start:
        card["clip_start"] = clip_start
    if clip_end:
        card["clip_end"] = clip_end
    return card


def build_staff_notification(
    analysis: dict, *, captured_at: str, camera_id: str
) -> dict | None:
    """Staff-facing terminal alert. Returns None when low-confidence (so we
    don't ping the staff for ambiguous detections)."""
    if analysis["confidence"] < LOW_CONFIDENCE_THRESHOLD:
        return None
    location_label = (
        "와인 코너 (BarCam)" if camera_id.startswith("booth-bar") else camera_id
    )
    # Build a richer summary so the staff terminal sees "[Voerzio Barolo
    # 2021 / hesitate] 결정 도움 필요 (12초간 들었다 놨다)" rather than just
    # the estimate/behavior pair.
    picked = analysis.get("picked_wine", "unknown")
    engagement = analysis.get("engagement")
    catalog = prompt_templates.WINE_CATALOG.get(picked)
    if catalog and engagement:
        prefix = f"[{catalog['name']} / {engagement}] "
    elif catalog:
        prefix = f"[{catalog['name']}] "
    elif engagement:
        prefix = f"[{engagement}] "
    else:
        prefix = ""
    summary = f"{prefix}{analysis['estimate']} ({analysis['behavior']})"
    notification = {
        "alert_id": str(uuid4()),
        "captured_at": captured_at,
        "location": location_label,
        "summary": summary,
        "ai_recommendation": analysis["action"],
        "urgency": analysis["urgency"],
        "actions_offered": ["respond_now", "snooze", "ignore"],
    }
    if catalog:
        notification["picked_wine"] = picked
        notification["picked_wine_meta"] = catalog
    if engagement:
        notification["engagement"] = engagement
    return notification


import bedrock_clip
import kvs_client
from datetime import timedelta


CLIP_HALF_WINDOW_SECONDS = int(os.environ.get("BOOTH_CLIP_HALF_WINDOW_SECONDS", "5"))


def _fetch_clip_window(*, stream_name: str, detected_at: datetime) -> bytes:
    """Legacy IoT Rule path (no longer reachable in production since CDK
    `f67f7f5` removed the `demo_booth_wine_agent_*_rule` topic rules).
    Kept as a fallback because the `clip_b64` else-branch in `run_agent`
    still references it. Safe to delete once we are confident no caller
    invokes Lambda without `clip_b64` populated.

    Spec §4.6 step 3: KVS GetMediaForFragmentList for [T-5, T+5] (10s total).
    Centred on the wine_moved detection timestamp — captures both the lead-up
    (customer reaching for bottle) and the follow-through (putting it back vs
    holding longer). Replaces the legacy T-10/T+0 window which only saw the
    pre-trigger frames.
    """
    half = CLIP_HALF_WINDOW_SECONDS
    start = detected_at - timedelta(seconds=half)
    return kvs_client.get_media_bytes(
        stream_name=stream_name,
        start_timestamp=start,
        duration_seconds=half * 2,
    )


def _remux_to_mp4(mkv_bytes: bytes) -> bytes:
    """MKV → MP4 via ffmpeg layer (/tmp). Reuses booth_agent's pattern."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        mkv_path = f"{td}/in.mkv"
        mp4_path = f"{td}/out.mp4"
        with open(mkv_path, "wb") as f:
            f.write(mkv_bytes)
        # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed ffmpeg arg list; paths are tempfile-managed
        subprocess.run(  # nosec B603
            ["/opt/bin/ffmpeg", "-y", "-i", mkv_path, "-c", "copy", mp4_path],
            check=True, capture_output=True,
        )
        with open(mp4_path, "rb") as f:
            return f.read()


def _normalize_mp4_for_pegasus(mp4_bytes: bytes) -> bytes:
    """Re-mux concatenated fragmented-MP4 chunks (from edge ringbuffer) into
    a single moov-at-front MP4 that Pegasus accepts. Edge attempts this too,
    but on failure forwards raw bytes — Lambda makes a second pass with the
    bundled ffmpeg layer so we always send a valid container.

    Pegasus has known constraints (duration ≥ 4 s, ≤ 60 s; ≤ 1080p; H.264).
    Edge ringbuffers are 1 s frags + 3 Mbps and pass H.264 fine; the most
    common reject is duration. We re-encode to baseline H.264 + bake in a
    shorter GOP to give Pegasus's demuxer a clean entry point.

    Falls back to the input bytes if ffmpeg fails (Pegasus will reject and
    we'll publish a fallback card).
    """
    import subprocess
    import tempfile
    if not mp4_bytes:
        return mp4_bytes
    with tempfile.TemporaryDirectory() as td:
        in_path = f"{td}/in.mp4"
        out_path = f"{td}/out.mp4"
        with open(in_path, "wb") as f:
            f.write(mp4_bytes)
        try:
            # `-fflags +genpts` rebuilds DTS/PTS the edge concat may have
            # lost; `-r 15` forces a stable frame rate so the duration is
            # well-defined; `-pix_fmt yuv420p` keeps Pegasus's decoder happy.
            # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed ffmpeg arg list; tempfile paths
            r = subprocess.run(  # nosec B603
                ["/opt/bin/ffmpeg", "-y", "-loglevel", "error",
                 "-fflags", "+genpts", "-i", in_path,
                 "-vf", "fps=15",
                 "-c:v", "libx264", "-preset", "ultrafast",
                 "-pix_fmt", "yuv420p",
                 "-movflags", "+faststart",
                 "-an", out_path],
                check=False, capture_output=True, timeout=20,
            )
            if r.returncode != 0:
                log.warning("normalize_mp4 failed rc=%s stderr=%s",
                            r.returncode, (r.stderr or b"")[:300])
                return mp4_bytes
        except Exception:
            log.exception("normalize_mp4 exception")
            return mp4_bytes
        # Probe the output for diagnostics — duration / codec / dims.
        try:
            # nosemgrep: dangerous-subprocess-use-audit -- shell=False; fixed ffmpeg arg list (probe of a tempfile)
            probe = subprocess.run(  # nosec B603
                ["/opt/bin/ffmpeg", "-i", out_path],
                capture_output=True, timeout=10,
            )
            stderr = (probe.stderr or b"").decode("utf-8", "replace")
            for line in stderr.splitlines():
                if "Duration:" in line or "Stream #" in line:
                    log.info("normalize_mp4 probe: %s", line.strip())
        except Exception:
            pass
        with open(out_path, "rb") as f:
            return f.read()


def _call_pegasus(mp4_bytes: bytes) -> str:
    return bedrock_clip.analyze_pegasus(mp4_bytes, prompt_templates.WINE_ANALYSIS_PROMPT)


def _claim_cycle(ddb_table, cycle_id: str) -> bool:
    """Conditional put — first writer wins. True if claim succeeded.

    Schema note (deviation from spec §4.6):
      The booth_interactions table PK is `interaction_id` (not `cycle_id`).
      We reuse the same table for cycle dedupe by writing a cycle row whose
      PK value equals the cycle_id string itself. The conditional check
      `attribute_not_exists(interaction_id)` is the canonical race-safe
      DDB primitive (only PK supports it). Cycle and interaction rows
      coexist in the same PK space — collision risk between UUID4
      interaction_ids and timestamp-hex cycle_ids is negligible.

    cycle row:
        interaction_id = cycle_id (PK value)
        cycle_id       = cycle_id (duplicate, for query convenience)
        sk             = "cycle"
        opened_at      = epoch seconds
        ttl            = opened_at + CYCLE_TTL_SECONDS
    """
    now = int(time.time())
    try:
        ddb_table.put_item(
            Item={
                "interaction_id": cycle_id,
                "cycle_id": cycle_id,
                "sk": "cycle",
                "opened_at": now,
                "ttl": now + CYCLE_TTL_SECONDS,
            },
            ConditionExpression="attribute_not_exists(interaction_id)",
        )
        return True
    except botocore.exceptions.ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def _coerce_bool(v) -> bool:
    """Defensive bool: accept native bool, int, or 'true'/'false' string."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes")
    return False


def _extract_event_fields(event: dict) -> dict:
    """Parse + normalise wine_moved payload (spec §4.6).

    Required: cycle_id (else ValueError → IoT rule will retry / drop).
    Optional with safe defaults:
        still_moving       → False (spec §5: missing still_moving = low engagement)
        heartbeat_summary  → {} → ticks_with_motion=0, total_moves=0
    """
    cycle_id = event.get("cycle_id")
    if not cycle_id:
        raise ValueError("wine_moved event missing required field: cycle_id")
    hb = event.get("heartbeat_summary") or {}
    return {
        "cycle_id": str(cycle_id),
        "camera_id": event.get("camera_id", ""),
        "detected_at": event.get("detected_at") or event.get("captured_at", ""),
        "still_moving": _coerce_bool(event.get("still_moving", False)),
        "ticks_with_motion": int(hb.get("ticks_with_motion", 0)),
        "total_moves": int(hb.get("total_moves", 0)),
        "clip_start": event.get("clip_start"),
        "clip_end":   event.get("clip_end"),
    }


def _observe(events: list[dict], iot, fields: dict, started_at: float, thing: str = "nvr-recorded") -> bool:
    """Step 2: observe. Returns still_engaged bool, emits timeline event.

    Pure mapping from payload — no DDB / KVS / Bedrock call. Spec §4.6 의
    'payload-carry vs query-back' 결정에 따라 wine.select 가 5초 동안 자체
    집계해서 보낸 still_moving 값을 그대로 사용.
    """
    still_engaged = bool(fields["still_moving"])
    _record(events, iot, "observe", started_at, {
        "still_engaged": still_engaged,
        "ticks_with_motion": fields["ticks_with_motion"],
        "total_moves": fields["total_moves"],
    }, thing=thing)
    return still_engaged


def _extract_cycle_id(events: list[dict]) -> str | None:
    """첫 detect step의 result.cycle_id를 자동 추출. Dashboard가 timeline
    을 활성 cycle 과 매핑할 때 사용한다. 없으면 dashboard 가 activeCycleId 로
    폴백하지만, 그 폴백은 동시 여러 cycle 이 in-flight 일 때 toast 가 다른
    cycle 에 잘못 붙어 무한히 살아남는 버그의 근원이라 가능하면 events 에서
    명시적으로 가져온다."""
    for ev in events:
        cid = (ev.get("result") or {}).get("cycle_id")
        if cid:
            return str(cid)
    return None


def _publish_timeline(iot, events: list[dict], thing: str = "nvr-recorded") -> None:
    body: dict = {"events": events}
    cycle_id = _extract_cycle_id(events)
    if cycle_id:
        body["cycle_id"] = cycle_id
    iot.publish(
        topic=f"{_topic_prefix(thing)}/agent_timeline",
        payload=json.dumps(body).encode("utf-8"),
    )


def _record(events: list[dict], iot, tool: str, started_at: float, result: dict, thing: str = "nvr-recorded") -> None:
    events.append({
        "tool": tool,
        "at_ms": int((time.monotonic() - started_at) * 1000),
        "result": result,
    })
    _publish_timeline(iot, events, thing=thing)


def run_agent(event: dict, *, iot, ddb_table) -> dict:
    """Spec §4.6 의 5-step wine flow: detect → observe → fetch_clip → analyze → notify."""

    # Extract thing from payload (for topic routing)
    thing = event.get("thing", "nvr-recorded")

    # ---- Step 1: detect (cycle dedupe) ---------------------------------
    cycle_id = event.get("cycle_id")
    if not cycle_id:
        # No cycle_id → malformed payload (or legacy zone_dwell). Refuse.
        log.warning("run_agent: missing cycle_id; refusing event_type=%s",
                    event.get("event_type"))
        return {"status": "invalid", "reason": "missing_cycle_id"}

    if not _claim_cycle(ddb_table, cycle_id):
        log.info("cycle dedupe: %s already claimed", cycle_id)
        iot.publish(
            topic=f"{_topic_prefix(thing)}/agent_timeline",
            payload=json.dumps({
                "events": [{"tool": "detect", "at_ms": 0,
                            "result": {"status": "duplicate", "cycle_id": cycle_id}}]
            }).encode("utf-8"),
        )
        return {"status": "duplicate", "cycle_id": cycle_id}

    fields = _extract_event_fields(event)
    started = time.monotonic()
    events: list[dict] = []
    log.info(
        "claimed cycle=%s still_moving=%s ticks_with_motion=%s total_moves=%s",
        fields["cycle_id"], fields["still_moving"],
        fields["ticks_with_motion"], fields["total_moves"],
    )
    _record(events, iot, "detect", started, {
        "cycle_id": fields["cycle_id"],
        "detected_at": fields["detected_at"],
    }, thing=thing)

    # ---- Step 2: observe (still_moving from payload) -------------------
    # NOTE (2026-05-15): low_engagement 게이트는 우회한다. 직접 invoke 경로로
    # 들어온 모든 이벤트는 Pegasus 분석을 끝까지 수행하고 guide_card를 발행한다.
    # still_moving=False 인 cycle 도 dashboard 가 muted tone으로 카드를 그릴
    # 수 있으니 분석 자체를 스킵하지 않는다. (이전 구현은 wine.select 의
    # heartbeat 집계가 제대로 안 잡히면 모든 cycle 을 스킵 → 데모에서 답이
    # 안 오는 증상으로 이어졌다.)
    _observe(events, iot, fields, started, thing=thing)

    # ---- Step 3: fetch_clip — prefer in-payload mp4 ([T-5, T+5] from edge ringbuffer)
    clip_b64 = event.get("clip_b64")
    if clip_b64:
        import base64
        try:
            raw = base64.b64decode(clip_b64)
            mp4 = _normalize_mp4_for_pegasus(raw)
            _record(events, iot, "fetch_clip", started, {
                "source": "edge_payload",
                "duration_s": 10,
                "size_bytes": len(mp4),
                "raw_size_bytes": len(raw),
            }, thing=thing)
        except Exception as e:
            log.exception("clip_b64 decode failed; falling back")
            _record(events, iot, "fetch_clip", started, {
                "error": type(e).__name__, "fallback": True,
            }, thing=thing)
            analysis = _fallback_payload()
            return _emit_notify_and_log(
                events=events, iot=iot, ddb_table=ddb_table,
                fields=fields, analysis=analysis, started=started, thing=thing,
            )
    else:
        # Legacy IoT Rule path (KVS GetMedia) — kept for backwards compat.
        detected_at_dt = datetime.fromisoformat(
            fields["detected_at"].replace("Z", "+00:00")
        )
        try:
            mkv = _fetch_clip_window(stream_name=KVS_STREAM_NAME,
                                     detected_at=detected_at_dt)
            mp4 = _remux_to_mp4(mkv)
            _record(events, iot, "fetch_clip", started, {
                "source": "kvs",
                "stream_name": KVS_STREAM_NAME,
                "duration_s": CLIP_HALF_WINDOW_SECONDS * 2,
                "size_bytes": len(mp4),
            }, thing=thing)
        except Exception as e:
            log.exception("fetch_clip failed; falling back")
            _record(events, iot, "fetch_clip", started, {
                "error": type(e).__name__, "fallback": True,
            }, thing=thing)
            analysis = _fallback_payload()
            return _emit_notify_and_log(
                events=events, iot=iot, ddb_table=ddb_table,
                fields=fields, analysis=analysis, started=started, thing=thing,
            )

    # ---- Step 4: analyze (Pegasus) -------------------------------------
    try:
        raw = _call_pegasus(mp4)
        log.info("pegasus raw response: %s", (raw or "")[:1500])
        analysis = parse_pegasus_output(raw)
        log.info("pegasus parsed: picked_wine=%s engagement=%s urgency=%s confidence=%.2f",
                 analysis.get("picked_wine"), analysis.get("engagement"),
                 analysis.get("urgency"), float(analysis.get("confidence", 0.0)))
    except Exception as e:
        log.exception("Pegasus analyze failed; falling back")
        _record(events, iot, "analyze", started, {
            "error": type(e).__name__, "fallback": True,
        }, thing=thing)
        analysis = _fallback_payload()
        return _emit_notify_and_log(
            events=events, iot=iot, ddb_table=ddb_table,
            fields=fields, analysis=analysis, started=started, thing=thing,
        )
    _record(events, iot, "analyze", started, {
        "urgency": analysis["urgency"],
        "confidence": analysis["confidence"],
        "fallback": analysis.get("fallback", False),
    }, thing=thing)

    # ---- Step 5: notify (guide_card + optional staff_notification) -----
    return _emit_notify_and_log(
        events=events, iot=iot, ddb_table=ddb_table,
        fields=fields, analysis=analysis, started=started, thing=thing,
    )


def _emit_notify_and_log(*, events, iot, ddb_table, fields, analysis, started, thing="nvr-recorded"):
    """Step 5 helper — publish guide_card, conditionally staff_notification,
    DDB log_interaction(status=completed), return result dict."""
    captured_at = fields["detected_at"]
    camera_id = fields["camera_id"]

    guide = build_guide_card(
        analysis,
        captured_at=captured_at,
        still_moving=fields.get("still_moving"),
        clip_start=fields.get("clip_start"),
        clip_end=fields.get("clip_end"),
    )
    iot.publish(
        topic=f"{_topic_prefix(thing)}/guide_card",
        payload=json.dumps(guide, ensure_ascii=False).encode("utf-8"),
    )
    staff = build_staff_notification(
        analysis, captured_at=captured_at, camera_id=camera_id
    )
    notify_result: dict[str, Any] = {
        "display_id": guide["display_id"],
        "published": True,
        "staff": False,
    }
    if staff is not None:
        iot.publish(
            topic=f"{_topic_prefix(thing)}/staff_notification",
            payload=json.dumps(staff, ensure_ascii=False).encode("utf-8"),
        )
        notify_result["alert_id"] = staff["alert_id"]
        notify_result["staff"] = True
    _record(events, iot, "notify", started, notify_result, thing=thing)

    interaction_id = str(uuid4())
    now = int(time.time())
    # DynamoDB rejects native floats; round-trip through json with parse_float=Decimal
    # to convert every nested float (e.g. analysis.confidence) into Decimal.
    from decimal import Decimal
    item = {
        "interaction_id": interaction_id,
        "cycle_id": fields["cycle_id"],
        "camera_id": camera_id,
        "captured_at": captured_at,
        "status": "completed",
        "analysis": analysis,
        "agent_tool_calls": events,
        "latency_total_ms": int((time.monotonic() - started) * 1000),
        "ttl": now + 30 * 24 * 3600,
    }
    item = json.loads(json.dumps(item, default=str), parse_float=Decimal)
    ddb_table.put_item(Item=item)
    return {
        "status": "completed",
        "cycle_id": fields["cycle_id"],
        "interaction_id": interaction_id,
        "analysis": analysis,
        "fallback": analysis.get("fallback", False),
    }


# ── Lambda entry ──────────────────────────────────────────────────────────────

_IOT = None
_DDB_TABLE = None


def _lazy_clients():
    global _IOT, _DDB_TABLE
    if _IOT is None:
        import boto3
        iot_client = boto3.client("iot")
        endpoint = iot_client.describe_endpoint(endpointType="iot:Data-ATS")
        _IOT = boto3.client(
            "iot-data", endpoint_url=f"https://{endpoint['endpointAddress']}"
        )
        _DDB_TABLE = boto3.resource("dynamodb").Table(INTERACTIONS_TABLE_NAME)
    return _IOT, _DDB_TABLE


def handler(event, _context):
    """Lambda entry. Accepts both:
      - direct invoke from edge wine.select v1.2.0+ (event has `clip_b64`)
      - legacy IoT Topic Rule trigger on demo/nvr/booth-bar-+/event
    """
    log.info("booth_wine_agent invoked: camera=%s payload=%s",
             event.get("camera_id"),
             json.dumps(event, ensure_ascii=False)[:500])
    iot, ddb = _lazy_clients()
    thing = event.get("thing", "nvr-recorded")
    try:
        return run_agent(event, iot=iot, ddb_table=ddb)
    except Exception:
        log.exception("booth_wine_agent failed")
        # publish a fallback guide_card so the booth never blanks out
        iot.publish(
            topic=f"{_topic_prefix(thing)}/guide_card",
            payload=json.dumps({
                "display_id": str(uuid4()),
                "captured_at": event.get("captured_at", ""),
                **_fallback_payload(),
            }, ensure_ascii=False).encode("utf-8"),
        )
        raise
