function resolveNarrativeEnabled(): boolean {
  // URL override wins so demo operator can flip off without rebuild.
  if (typeof window !== "undefined") {
    const search = new URLSearchParams(window.location.search);
    const q = search.get("narrative");
    if (q === "off") return false;
    if (q === "on") return true;
  }
  const raw = import.meta.env.VITE_NARRATIVE_ENABLED;
  if (raw === undefined || raw === "") return true; // default on
  return raw !== "false" && raw !== "0";
}

function resolveHeatmapEnabled(): boolean {
  if (typeof window !== "undefined") {
    const search = new URLSearchParams(window.location.search);
    const q = search.get("heatmap");
    if (q === "off") return false;
    if (q === "on") return true;
  }
  const raw = import.meta.env.VITE_HEATMAP_ENABLED;
  if (raw === undefined || raw === "") return true;
  return raw !== "false" && raw !== "0";
}

export const env = {
  awsRegion: import.meta.env.VITE_AWS_REGION ?? "ap-northeast-2",
  cognitoIdentityPoolId: import.meta.env.VITE_COGNITO_IDENTITY_POOL_ID ?? "",
  iotEndpoint: import.meta.env.VITE_IOT_ENDPOINT ?? "",
  apiBaseUrl: import.meta.env.VITE_API_BASE_URL ?? "",
  mqttMode: (import.meta.env.VITE_MQTT_MODE ?? "mock") as "live" | "mock",
  guestRoleArn: import.meta.env.VITE_GUEST_ROLE_ARN ?? "",
  adminUserPoolId: import.meta.env.VITE_ADMIN_USER_POOL_ID ?? "",
  adminUserPoolClientId: import.meta.env.VITE_ADMIN_USER_POOL_CLIENT_ID ?? "",
  narrativeEnabled: resolveNarrativeEnabled(),
  heatmapEnabled: resolveHeatmapEnabled(),
} as const;

export function assertLiveConfig(): void {
  if (env.mqttMode !== "live") return;
  const missing: string[] = [];
  if (!env.cognitoIdentityPoolId) missing.push("VITE_COGNITO_IDENTITY_POOL_ID");
  if (!env.iotEndpoint) missing.push("VITE_IOT_ENDPOINT");
  if (missing.length) {
    throw new Error(
      `[env] VITE_MQTT_MODE=live 에 필요한 환경 변수가 비어있습니다: ${missing.join(", ")}`,
    );
  }
}
