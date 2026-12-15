import { env } from "../env";
import { useAuth } from "../store/useAuth";

type ValidMode =
  | "count"
  | "watch"
  | "zone_dwell"
  | "line_crossing";

export type ProducerCamera = {
  camera_id: string;
  stream_name: string;
  rtsp_url: string;
};

export type Zone = {
  zone: string;
  rect: [number, number, number, number];
  threshold_seconds: number;
};

export type Line = {
  line_id: string;
  a: [number, number];
  b: [number, number];
  in_side: "positive" | "negative";
};

export type InferenceCamera = {
  camera_id: string;
  modes: ValidMode[];
  watch_items?: string;
  zones?: Zone[];
  lines?: Line[];
};

export type ConfigResponse = {
  deployment: {
    deploymentId: string;
    deploymentStatus: string;
    creationTimestamp: string;
    name?: string;
  } | null;
  producer_cameras: ProducerCamera[];
  inference_cameras: InferenceCamera[];
  component_versions: Record<string, string>;
};

export type Deployment = {
  deploymentId: string;
  deploymentName?: string;
  deploymentStatus?: string;
  creationTimestamp?: string;
  isLatestForTarget?: boolean;
};

export type Preset = { name: string; description: string };

export type EventCounts = {
  window_minutes: number;
  events_by_type: Record<string, number>;
  counts_by_key: Record<string, number>;
  cutoff_iso: string;
};

export type NvrInstance = {
  instance_id: string;
  name: string;
  state: string;
  private_ip: string;
  public_ip: string;
  launch_time: string | null;
};

async function adminFetch<T>(path: string, init?: RequestInit): Promise<T> {
  if (!env.apiBaseUrl) throw new Error("VITE_API_BASE_URL not configured");
  const token = useAuth.getState().getIdToken();
  if (!token) throw new Error("not authenticated");
  const res = await fetch(`${env.apiBaseUrl}${path}`, {
    ...init,
    headers: {
      ...(init?.headers || {}),
      "Content-Type": "application/json",
      Authorization: token,
    },
  });
  if (res.status === 401 || res.status === 403) {
    useAuth.getState().signOut();
    throw new Error(`auth expired (${res.status})`);
  }
  if (!res.ok) {
    const msg = await res.text().catch(() => res.statusText);
    throw new Error(`${res.status} ${msg}`);
  }
  return (await res.json()) as T;
}

export const adminApi = {
  getConfig: () => adminFetch<ConfigResponse>("/admin/nvr/config"),
  putConfig: (body: {
    producer_cameras: ProducerCamera[];
    inference_cameras: InferenceCamera[];
  }) =>
    adminFetch<{ deploymentId: string; deploymentName: string }>(
      "/admin/nvr/config",
      { method: "PUT", body: JSON.stringify(body) },
    ),
  listDeployments: () =>
    adminFetch<{ deployments: Deployment[] }>("/admin/nvr/deployments"),
  getDeployment: (id: string) =>
    adminFetch<Deployment>(`/admin/nvr/deployment/${encodeURIComponent(id)}`),
  listPresets: () =>
    adminFetch<{ presets: Preset[] }>("/admin/nvr/presets"),
  applyPreset: (name: string) =>
    adminFetch<{ deploymentId: string; deploymentName: string }>(
      `/admin/nvr/presets/${encodeURIComponent(name)}/apply`,
      { method: "POST" },
    ),
  eventCounts: (minutes = 5) =>
    adminFetch<EventCounts>(`/admin/nvr/events/counts?minutes=${minutes}`),

  // Phase B: NVR Control plane.
  listNvrInstances: () =>
    adminFetch<{ instances: NvrInstance[] }>("/admin/nvr-control"),
  rebootNvr: (instance_id: string) =>
    adminFetch<{ instance_id: string; status: string }>(
      "/admin/nvr-control/reboot",
      { method: "POST", body: JSON.stringify({ instance_id }) },
    ),
  redeployNvr: (thing_name: string) =>
    adminFetch<{ thing_name: string; deployment_id: string }>(
      "/admin/nvr-control/deploy",
      { method: "POST", body: JSON.stringify({ thing_name }) },
    ),
};
