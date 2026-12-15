export type Env = "live" | "recorded";
export type Role = "street" | "booth";

export const envFromThing = (thing: string): Env =>
  thing === "nvr-live" ? "live" : "recorded";

export const thingFromEnv = (env: Env): string => `nvr-${env}`;

export const getStreamName = (thing: string, role: Role): string => {
  const env = envFromThing(thing);
  if (role === "booth") return `demo-booth-bar-${env}`;
  return `demo-${role}-${env}`;
};

export const getSignalingChannel = (thing: string, role: Role): string =>
  `${thing}-${role}-signaling`;

export const getCommandTopic = (thing: string, kind: "narrate" | "rtsp_reload"): string =>
  `demo/${thing}/cmd/${kind}`;
