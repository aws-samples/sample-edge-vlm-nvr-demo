# Documentation

Documentation for the AWS Summit Seoul 2026 booth demo — an edge
VLM-powered NVR built on IoT Greengrass, Kinesis Video Streams, and Amazon
Bedrock. Start with the repository [README](../README.md) for the elevator
pitch and scenario tour, then come here for depth.

## Contents

| Document | What it covers |
|----------|----------------|
| [INSTALL.md](INSTALL.md) | Step-by-step deployment: ffmpeg layer, CDK stacks, edge NVR bootstrap, dashboard hosting, demo video feeds, teardown |
| [architecture.md](architecture.md) | System-wide architecture: components, data flow from RTSP frame to dashboard narrative, and how the pieces fit |
| [edge.md](edge.md) | The Greengrass edge: `street.analyze`, `wine.select`, `kvs.producer` — inference loops, ring buffer, WebRTC, triggers |
| [cloud.md](cloud.md) | The AWS side: VLM gateway and adapters, agent/narrator Lambdas, cost metering, storage, IoT topics |
| [dashboard.md](dashboard.md) | The React dashboard: pages, MQTT/WebRTC providers, live vs. recorded routes, admin console |
| [operations.md](operations.md) | Running the demo: runbooks, health checks, common failures and recovery |
| [camera-setup.md](camera-setup.md) | Physical PoE camera install, RTSP URL formats and verification, wiring URLs into the Greengrass deployment |
| [constraints.md](constraints.md) | The C-01…C-04 design constraints, SECURITY-xx rules, and the project glossary |
| [decisions/kvs-getmedia-remux.md](decisions/kvs-getmedia-remux.md) | ADR: why clips are fetched with GetMedia + ffmpeg remux instead of GetClip (latency benchmarks included) |
| `images/` | Screenshots and diagrams referenced by the docs and the repo README |

## Suggested reading order

1. **[constraints.md](constraints.md)** — the four constraints explain *why*
   the design looks the way it does; code comments cite them by number.
2. **[architecture.md](architecture.md)** — the big picture.
3. **[edge.md](edge.md)** and **[cloud.md](cloud.md)** — the two halves of
   the pipeline, in whichever order matches your interest.
4. **[dashboard.md](dashboard.md)** — how it all becomes visible.
5. **[INSTALL.md](INSTALL.md)** — when you're ready to deploy it yourself.
6. **[camera-setup.md](camera-setup.md)** — only needed for the live-camera
   environment; the recorded environment runs camera-free.
7. **[operations.md](operations.md)** — before running it in front of an
   audience.

## Conventions

- Constraint codes (`C-01`…`C-04`) and security codes (`SECURITY-xx`) are
  stable identifiers shared between docs and code comments — see
  [constraints.md](constraints.md).
- All Greengrass components version together at `1.0.0`; recipe YAML is the
  single source of truth for versions.
- Architecture decisions live under [decisions/](decisions/) as ADRs.
