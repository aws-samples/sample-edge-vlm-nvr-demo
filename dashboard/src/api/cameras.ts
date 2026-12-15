import { restGet, restPut } from "./rest";
import { env } from "../env";

export type Camera = {
  stream_name: string;
  stream_arn: string;
  status: "CREATING" | "ACTIVE" | "UPDATING" | "DELETING";
  creation_time: string;
  data_retention_hours: number;
  media_type: string;
};

export type HlsSession = {
  stream_name: string;
  mode: "LIVE" | "LIVE_REPLAY" | "ON_DEMAND";
  url: string;
  expires_in_seconds: number;
  issued_at: number;
};

export async function listCameras(): Promise<Camera[]> {
  if (!env.apiBaseUrl) return mockCameras();
  try {
    return await restGet<Camera[]>("/cameras");
  } catch (err) {
    console.warn("[cameras] list failed, falling back to mock", err);
    return mockCameras();
  }
}

export async function getHlsSession(
  streamName: string,
  mode: HlsSession["mode"] = "LIVE",
): Promise<HlsSession> {
  // Without an apiBaseUrl the dashboard is running fully offline (dev/mock
  // mode) — surfacing a Big Buck Bunny sample there is harmless.
  if (!env.apiBaseUrl) return mockHls(streamName, mode);
  // In live mode we intentionally do NOT fall back to the public sample HLS:
  // 2026-05-05 regression — a 404 (stream not found) made the Street tab
  // silently play Big Buck Bunny, masking the real Phase-B stream-name drift.
  return await restGet<HlsSession>(
    `/cameras/${encodeURIComponent(streamName)}/hls?mode=${mode}`,
  );
}

/**
 * Fetch a bounded ON_DEMAND HLS session for the [start, end] window.
 *
 * Mirrors getHlsSession but routes through the cameras Lambda's
 * `mode=clip` branch (added in Task 6). Server replies with the same
 * HlsSession shape — `mode` will be `ON_DEMAND` for clip sessions.
 *
 * Pre-1.2.0 callers (no clip_start/clip_end) should not call this; we
 * have no graceful "live fallback" because the demo's intent is to
 * show the analysed window. The caller decides what to do on failure.
 */
export async function getHlsClipSession(
  streamName: string,
  start: string,
  end: string,
): Promise<HlsSession> {
  if (!env.apiBaseUrl) return mockHls(streamName, "ON_DEMAND");
  const qs = new URLSearchParams({
    mode: "clip",
    start,
    end,
  });
  return await restGet<HlsSession>(
    `/cameras/${encodeURIComponent(streamName)}/hls?${qs.toString()}`,
  );
}

export type RtspCamera = { name: string; rtsp_url: string };
export type RtspConfig = { live: RtspCamera[]; recorded: RtspCamera[] };

export async function getRtspConfig(): Promise<RtspConfig> {
  return restGet<RtspConfig>("/admin/cameras");
}

export async function updateRtsp(
  name: string,
  rtsp_url: string,
): Promise<RtspCamera> {
  return restPut<RtspCamera>(
    `/admin/cameras/${encodeURIComponent(name)}/rtsp`,
    { rtsp_url },
  );
}

function mockCameras(): Camera[] {
  return [
    {
      stream_name: "demo-nvr-cam-01",
      stream_arn: `arn:aws:kinesisvideo:${env.awsRegion}:000000000000:stream/demo-nvr-cam-01/0`,
      status: "ACTIVE",
      creation_time: new Date().toISOString(),
      data_retention_hours: 1,
      media_type: "video/h264",
    },
    {
      stream_name: "demo-nvr-cam-02",
      stream_arn: `arn:aws:kinesisvideo:${env.awsRegion}:000000000000:stream/demo-nvr-cam-02/0`,
      status: "ACTIVE",
      creation_time: new Date().toISOString(),
      data_retention_hours: 1,
      media_type: "video/h264",
    },
    {
      stream_name: "demo-nvr-cam-03",
      stream_arn: `arn:aws:kinesisvideo:${env.awsRegion}:000000000000:stream/demo-nvr-cam-03/0`,
      status: "CREATING",
      creation_time: new Date().toISOString(),
      data_retention_hours: 1,
      media_type: "video/h264",
    },
  ];
}

function mockHls(streamName: string, mode: HlsSession["mode"]): HlsSession {
  // Big Buck Bunny HLS as a safe public sample
  return {
    stream_name: streamName,
    mode,
    url: "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8",
    expires_in_seconds: 300,
    issued_at: Math.floor(Date.now() / 1000),
  };
}
