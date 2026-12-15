import type { ZoneSet, LinePass, SuggestResponse } from "../store/useZoneCalibrate";
import { fetchSigned } from "./signed";

export async function suggestZones(
  thing: string, image_b64: string, prompt?: string,
): Promise<SuggestResponse> {
  const hint = prompt?.trim();
  const resp = await fetchSigned("/api/zones/suggest", {
    method: "POST",
    body: JSON.stringify({ thing, image_b64, ...(hint ? { prompt: hint } : {}) }),
  });
  if (!resp.ok) throw new Error(`suggest failed: ${resp.status}`);
  return (await resp.json()) as SuggestResponse;
}

export async function applyZones(
  thing: string, zones: ZoneSet, line_pass: LinePass,
): Promise<{ deploymentId: string; iotJobId: string }> {
  const resp = await fetchSigned("/api/zones/apply", {
    method: "POST",
    body: JSON.stringify({ thing, zones, line_pass }),
  });
  if (!resp.ok) throw new Error(`apply failed: ${resp.status}`);
  return await resp.json();
}

/** Fetches the latest pre-overlay raw frame the edge has uploaded to S3.
 *  Returns the base64-encoded JPEG (no data: prefix). */
export async function getSnapshot(thing: string): Promise<string> {
  const resp = await fetchSigned("/api/zones/snapshot", {
    method: "POST",
    body: JSON.stringify({ thing }),
  });
  if (!resp.ok) {
    const detail = await resp.json().catch(() => ({}));
    throw new Error(detail.error || `snapshot failed: ${resp.status}`);
  }
  const data = (await resp.json()) as { image_b64: string };
  return data.image_b64;
}
