# Camera Setup Guide

How to physically install PoE cameras, put them on the network, verify their
RTSP streams, and wire those streams into the Greengrass edge deployment.

This guide applies to the **live** environment only (`/live/*` pages, thing
`nvr-live`); the **recorded** environment replays MP4s over RTSP (MediaMTX on
an EC2 "CCTV" instance) and needs no camera hardware.

---

## 1. Hardware

| Item | Example used in the demo | Role |
|------|--------------------------|------|
| IP camera x2 | Dahua SKD-DM2A1-W (OEM) | RTSP video source (street + booth bar) |
| PoE+ switch | TP-Link Omada DS110GMP | Camera power + network hub |
| NVR host | Linux x86_64 box (or the EC2-simulated NVR) | Runs Greengrass v2 + edge ML |
| Ethernet cables | Cat5e/6 RJ45 | Camera, router, NVR uplink |

Any camera works as long as it can serve **H.264 over RTSP** (TCP) and is
powered by **PoE (IEEE 802.3af/at)** or a DC adapter. The demo cameras output
1920x1080 @ 30 fps, H.264 High Profile, with 20 m IR.

> **Cameras stay dumb by design.** Signed OEM firmware blocks custom
> binaries, so the camera only outputs RTSP; all compute (YOLO tracking, ring
> buffer, KVS, WebRTC) runs on the NVR via Greengrass components (all `1.0.0`).

## 2. Physical wiring

```
                      PoE+ switch (e.g. DS110GMP)
                ┌─────────────────────────────────────┐
                │ [1] [2] [3] [4] [5] [6] [7] [8]     │  <- PoE+ ports (powered)
                │ [9] [10]                            │  <- uplink ports (no PoE)
                └──┬────┬───────────────┬─────────────┘
                   │    │               │
            PoE cable   PoE cable       plain cable
                   │    │               │
                   v    v               v
             street cam  booth cam    router (internet)
             (port 1)    (port 2)     (port 9 or 10)
```

| From | To | Switch port | Notes |
|------|----|-------------|-------|
| Street camera | switch | **1** (PoE+) | no power adapter needed |
| Booth bar camera | switch | **2** (PoE+) | no power adapter needed |
| Router | switch | **9** (uplink) | internet access for the NVR |
| NVR host | switch | **10** (uplink) | use a USB-C to RJ45 adapter if the host has no Ethernet port |

- Ports 1-8 supply PoE+ power — cameras only. Ports 9-10 are plain uplinks
  for the router and the NVR host.
- The switch powers the cameras over the LAN cable; only the switch itself
  plugs into a wall outlet. A DC 12 V adapter is needed only without a PoE
  switch. Cameras take roughly 30 seconds to boot after power-up.

## 3. Camera network configuration

Find the camera's IP (it usually DHCPs from the router):

```bash
nmap -sn 192.168.0.0/24        # try 192.168.1.0/24 too
arp -a                          # or check the router's client list
# vendor discovery tools (e.g. Dahua ConfigTool) also work
```

Open `http://<camera-ip>` in a browser, log in with the factory credentials,
and **change the default password immediately**. Then set the video encoding
(Settings -> Camera -> Video or equivalent):

| Setting | Main stream | Sub stream |
|---------|-------------|------------|
| Codec | H.264 High | H.264 Main |
| Resolution | 1920x1080 | 704x576 |
| FPS | 30 | 15 |
| Bitrate | CBR 4096 kbps | CBR 512 kbps |
| I-frame interval | 30 (= 1 s) | 30 |
| Smart codec | OFF | OFF |

A 1-second I-frame interval matters: the `kvs.producer` component streams
1-second fragments to Kinesis Video Streams, and fragment boundaries need
regular keyframes. Smart/adaptive codecs produce irregular GOPs — keep them
off.

## 4. RTSP URL formats

URL paths are vendor-specific. `admin:password@<IP>` below is a generic
placeholder — substitute your camera's actual credentials and address.

```
# Dahua-style firmware
main stream: rtsp://admin:password@<IP>/cam/realmonitor?channel=1&subtype=0
sub stream:  rtsp://admin:password@<IP>/cam/realmonitor?channel=1&subtype=1

# Common OEM firmware variant
main stream: rtsp://admin:password@<IP>/stream1
sub stream:  rtsp://admin:password@<IP>/stream2
```

Other brands publish their own path schemes (vendor docs or ONVIF discovery);
the verification commands below work for any of them.

## 5. Verify the stream from the NVR host

Run these on the NVR host (or any machine on the same LAN). Use TCP
transport — the edge pipeline also captures RTSP over TCP.

```bash
# Probe codec/resolution/fps without opening a window
ffprobe -v error -rtsp_transport tcp -show_streams \
    "rtsp://admin:password@<IP>/cam/realmonitor?channel=1&subtype=0"

# Watch the live video
ffplay -rtsp_transport tcp \
    "rtsp://admin:password@<IP>/cam/realmonitor?channel=1&subtype=0"
```

Expect `codec_name=h264`, `width=1920`, `height=1080`. If you get a black
window, try the sub stream (`subtype=1` / `stream2`).

## 6. Wire the RTSP URLs into the Greengrass deployment

Each camera feeds a specific component configuration:

| Camera | Component | Config key |
|--------|-----------|------------|
| Street | `com.demo.nvr.street.analyze` | `RtspUrl` |
| Booth bar | `com.demo.wine.select` | `RtspUrl` |
| Booth bar | `com.demo.nvr.kvs.producer` | `Cameras` (JSON array of `{camera_id, rtsp_url, stream_name}`) |

**At bootstrap (live environment).** `infra/scripts/register-nvr.sh` with
`NVR_ENV=live` resolves the URLs from SSM Parameter Store and merges them into
the initial Greengrass deployment. Create the parameters *before* the NVR
boots:

```bash
aws ssm put-parameter --type String --overwrite \
    --name "/demo/nvr/<THING_NAME>/rtsp/street" \
    --value "rtsp://admin:password@<street-cam-ip>/cam/realmonitor?channel=1&subtype=0"
aws ssm put-parameter --type String --overwrite \
    --name "/demo/nvr/<THING_NAME>/rtsp/booth" \
    --value "rtsp://admin:password@<booth-cam-ip>/cam/realmonitor?channel=1&subtype=0"
```

`<THING_NAME>` is the IoT thing name, e.g. `nvr-live`.

**Changing a URL later.** Two options:

1. **Admin console** (`/admin` -> camera config): `PUT
   /admin/cameras/{name}/rtsp` stores the new URL in SSM and publishes an
   MQTT `rtsp_reload` command; the edge components hot-reload their capture
   without a redeployment.
2. **New Greengrass deployment**: push a `configurationUpdate` merge for the
   keys in the table above (this is exactly what `register-nvr.sh` does on
   first boot).

## 7. Example IP plan

| Device | IP (example) | Ports |
|--------|--------------|-------|
| Router | 192.168.0.1 | DHCP server |
| PoE switch | 192.168.0.2 | mgmt UI: 80 |
| Street camera | 192.168.0.100 | RTSP: 554, HTTP: 80 |
| Booth bar camera | 192.168.0.101 | RTSP: 554, HTTP: 80 |
| NVR host | 192.168.0.10 | — |

Prefer DHCP reservations (by MAC) on the router so camera IPs — and therefore
the RTSP URLs stored in SSM — survive reboots.

## 8. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Camera LED stays off | plugged into a non-PoE port | move to ports 1-8 |
| Camera not in nmap scan | different subnet | scan both `192.168.0.0/24` and `192.168.1.0/24` |
| RTSP connection refused | credentials changed/unknown | factory-reset the camera (hold reset ~10 s) |
| ffplay shows black video | codec/profile mismatch | try the sub stream; force H.264 in the camera UI |
| Stream stutters or drops | UDP transport over lossy LAN | always pass `-rtsp_transport tcp` (the edge does) |
| Edge ignores a new URL | SSM updated but no reload | trigger the admin-console reload or create a new deployment |
