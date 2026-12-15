# ADR: KVS Video Retrieval — GetMedia + ffmpeg Remux over GetClip

**Status**: Accepted (April 2026)

## Context

Lambdas that analyze video pull clips out of Kinesis Video Streams and hand
them to TwelveLabs Pegasus 1.2, which **accepts MP4 only**. KVS offers two
retrieval APIs:

| API | Returns | How it works |
|-----|---------|--------------|
| **GetClip** | MP4 | extracts archived, fully-indexed fragments |
| **GetMedia** | MKV | reads the live stream directly from a start timestamp |

GetClip's MP4 could go straight to Pegasus, but it only serves *completed and
indexed* fragments. GetMedia starts immediately but returns MKV, which must be
remuxed before Pegasus accepts it.

### Option A — GetClip (direct MP4)

```
T=0     event detected
+1-10 s wait for fragment completion (KVS stores per fragment; incomplete ones are not queryable)
+2-5 s  KVS internal indexing
+1-3 s  GetClip call + download
+5-15 s Pegasus analysis
+3-7 s  Claude + SNS
─────────────────────────────
total:  12-40 s (avg ~25 s)
```

- Simple: no ffmpeg, format already Pegasus-compatible.
- But the fragment-completion wait is unavoidable and **non-deterministic**:
  an event landing just after a fragment opens stalls up to a full fragment.

### Option B — GetMedia + ffmpeg remux (chosen)

```
T=0      event detected
+1-3 s   GetMedia call + stream receive (no fragment wait)
+0.3-1 s ffmpeg remux MKV -> MP4 (-c copy, no re-encode)
+5-15 s  Pegasus analysis
+3-7 s   Claude + SNS
─────────────────────────────
total:   9-26 s (avg ~15 s)
```

- No fragment wait — latency becomes deterministic, starting the moment the
  event fires.
- Remux is a container rewrite only (`-c copy`): no quality loss, sub-second.
- Cost: a static ffmpeg binary must ship with the Lambda, remux failures need
  handling, and local development needs ffmpeg installed.

## Decision

**Adopt GetMedia + ffmpeg remux.** The fragment-completion wait alone exceeds
the entire GetMedia + remux overhead.

| | GetClip | GetMedia + remux |
|--|---------|------------------|
| Retrieval latency (API to Pegasus-ready bytes) | ~10-18 s | ~1.3-4 s |
| Latency determinism | non-deterministic (fragment-length dependent) | deterministic |
| Pegasus format compatibility | immediate | after remux |
| Lambda complexity | low | ffmpeg layer + error path |

Measured against a live stream — same window via both APIs, receive +
convert included:

```
GetMedia + remux   total=2.1s (endpoint=0.2s  recv=1.6s  conv=0.3s)
GetClip            total=8.4s (endpoint=0.2s  recv=8.2s)
-> GetMedia+remux faster by 6.3s on average
```

Reproduce with `cloud/tools/benchmark_kvs.py` (a KVS streaming client must be
running, e.g. `python sample/kvs_stream_client.py --loops 0`):

```bash
python cloud/tools/benchmark_kvs.py --runs 10 --pre-seconds 10
```

## Consequences

**Positive**

- End-to-end event-to-alert latency drops by ~10 s on average and — more
  important for a live demo — stops varying with fragment boundaries.
- `-c copy` preserves the original H.264 bitstream: no quality loss.

**Negative / accepted costs**

- A static ffmpeg binary ships as a Lambda layer. It is *not* committed to
  git: `make -C infra/layers/ffmpeg` downloads it once before `cdk deploy`;
  the layer mounts it at `/opt/bin/ffmpeg` (`FFMPEG_BIN` env var).
- Remux failure becomes an error path the callers must handle.
- Local development and CI need ffmpeg available.

**C-01 (Zero Persistence) compliance**

Both the MKV input and MP4 output live only in memory (or ephemeral `/tmp`
scratch deleted in `finally`): MKV bytes are released immediately after remux,
MP4 bytes immediately after analysis. Nothing reaches durable storage.

**How the implementation evolved**

The decision (MKV fetch + ffmpeg conversion, never GetClip) still stands; the
moving parts have since been consolidated:

- The remux helper lives in the shared layer
  (`cloud/layers/vlm_shared/python/vlm_shared/media.py`), invoked by the VLM
  gateway (`cloud/lambdas/vlm_gateway`) for every video input. For edge-sliced
  *fragmented* MP4, plain `-c copy` output is rejected by Pegasus, so the
  helper re-encodes (`libx264`, 15 fps, `+faststart`).
- The booth agent (`cloud/lambdas/booth_wine_agent/kvs_client.py`) fetches
  archived fragments via `ListFragments` + `GetMediaForFragmentList` — same
  MKV-plus-remux shape, but without GetMedia's 1x realtime pacing.
- The ffmpeg layer is defined in `infra/stacks/functions_stack.py` /
  `infra/stacks/booth_stack.py`, built by `infra/layers/ffmpeg/Makefile`; the
  latency comparison tool remains at `cloud/tools/benchmark_kvs.py`.
