import { fromCognitoIdentityPool } from "@aws-sdk/credential-providers";
import {
  CognitoIdentityClient,
  GetIdCommand,
} from "@aws-sdk/client-cognito-identity";
import { SignatureV4 } from "@aws-sdk/signature-v4";
import { Sha256 } from "@aws-crypto/sha256-js";
import mqtt from "mqtt";
import { env } from "../env";

// AWS IoT MQTT over WebSocket requires SigV4 presigned URL. Previously we used
// aws-iot-device-sdk-v2 but its browser build (1.26.x) silently hangs on
// connect() under Vite with selective node-polyfills (observed: WebSocket is
// never even opened, no errors in console). mqtt.js + a hand-built presigned
// URL is the pattern AWS publishes for browser clients and is far easier to
// debug.
const IOT_POLICY_NAME = "demo-dashboard-iot-policy";

async function ensureIotPolicyAttached(
  identityId: string,
  credentials: {
    accessKeyId: string;
    secretAccessKey: string;
    sessionToken?: string;
  },
): Promise<void> {
  // AttachPolicy (v2) does NOT work with Cognito Identity IDs — the call
  // returns 200 but the policy is never actually attached, which leaves the
  // MQTT CONNECT silently failing (server closes with code 1005 after CONNECT).
  // AttachPrincipalPolicy is the legacy v1 API that IoT requires for
  // Cognito Identity principals; AWS SDK v3 still exposes it.
  const { IoTClient, AttachPrincipalPolicyCommand } = await import(
    "@aws-sdk/client-iot"
  );
  const client = new IoTClient({ region: env.awsRegion, credentials });
  try {
    await client.send(
      new AttachPrincipalPolicyCommand({
        policyName: IOT_POLICY_NAME,
        principal: identityId,
      }),
    );
  } catch (err) {
    const msg = String(err);
    if (!msg.includes("already")) {
      console.warn("[mqtt] AttachPrincipalPolicy:", msg);
    }
  }
}

/**
 * Build an AWS IoT MQTT over WebSocket SigV4 presigned URL.
 * Reference: https://docs.aws.amazon.com/iot/latest/developerguide/custom-auth.html
 * and Amplify's signer (`@aws-amplify/pubsub`) follow the same algorithm.
 */
async function buildPresignedIotUrl(creds: {
  accessKeyId: string;
  secretAccessKey: string;
  sessionToken?: string;
}): Promise<string> {
  const signer = new SignatureV4({
    credentials: {
      accessKeyId: creds.accessKeyId,
      secretAccessKey: creds.secretAccessKey,
      // sessionToken intentionally omitted here: for IoT presigned URLs the
      // token goes in the URL *after* signing, not into the signature.
    },
    region: env.awsRegion,
    service: "iotdevicegateway",
    sha256: Sha256,
  });

  const signed = await signer.presign(
    {
      method: "GET",
      protocol: "wss:",
      hostname: env.iotEndpoint,
      path: "/mqtt",
      headers: { host: env.iotEndpoint },
      query: {},
    },
    { expiresIn: 300 },
  );

  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(signed.query ?? {})) {
    if (typeof v === "string") qs.append(k, v);
    else if (Array.isArray(v)) for (const item of v) qs.append(k, item);
  }
  let url = `wss://${env.iotEndpoint}/mqtt?${qs.toString()}`;
  if (creds.sessionToken) {
    url += `&X-Amz-Security-Token=${encodeURIComponent(creds.sessionToken)}`;
  }
  return url;
}

export type MqttMessageHandler = (topic: string, payload: unknown) => void;

export interface MqttClientLike {
  connect(): Promise<void>;
  subscribe(topic: string): Promise<void>;
  onMessage(handler: MqttMessageHandler): void;
  onStatusChange(
    handler: (s: "connecting" | "connected" | "disconnected") => void,
  ): void;
  publish(topic: string, payload: unknown): void;
  disconnect(): Promise<void>;
}

export async function createLiveMqttClient(
  clientId: string,
): Promise<MqttClientLike> {
  const cognito = new CognitoIdentityClient({ region: env.awsRegion });
  const { IdentityId } = await cognito.send(
    new GetIdCommand({ IdentityPoolId: env.cognitoIdentityPoolId }),
  );
  if (!IdentityId) throw new Error("Cognito GetId returned no IdentityId");

  const credsProvider = fromCognitoIdentityPool({
    clientConfig: { region: env.awsRegion },
    identityPoolId: env.cognitoIdentityPoolId,
  });
  const creds = await credsProvider();

  await ensureIotPolicyAttached(IdentityId, {
    accessKeyId: creds.accessKeyId,
    secretAccessKey: creds.secretAccessKey,
    sessionToken: creds.sessionToken,
  });

  const url = await buildPresignedIotUrl({
    accessKeyId: creds.accessKeyId,
    secretAccessKey: creds.secretAccessKey,
    sessionToken: creds.sessionToken,
  });

  const client = mqtt.connect(url, {
    clientId,
    protocolVersion: 4,
    clean: true,
    keepalive: 30,
    reconnectPeriod: 5000,
    connectTimeout: 15_000,
    manualConnect: true,
    // IoT over WSS expects no username/password — auth is baked into the URL.
  });

  const statusHandlers: Array<
    (s: "connecting" | "connected" | "disconnected") => void
  > = [];
  const messageHandlers: MqttMessageHandler[] = [];
  let status: "connecting" | "connected" | "disconnected" = "connecting";
  const setStatus = (s: typeof status) => {
    status = s;
    for (const h of statusHandlers) h(s);
  };

  client.on("connect", () => {
    console.info("[mqtt] connected");
    setStatus("connected");
  });
  client.on("reconnect", () => {
    console.info("[mqtt] reconnect");
    setStatus("connecting");
  });
  client.on("close", () => setStatus("disconnected"));
  client.on("offline", () => setStatus("disconnected"));
  client.on("error", (err) => {
    console.error("[mqtt] error", err);
  });
  client.on("message", (topic, payload) => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(new TextDecoder().decode(payload));
    } catch {
      parsed = new TextDecoder().decode(payload);
    }
    for (const h of messageHandlers) h(topic, parsed);
  });

  return {
    async connect() {
      setStatus("connecting");
      client.connect();
      await new Promise<void>((resolve, reject) => {
        const onConnect = () => {
          cleanup();
          resolve();
        };
        const onError = (err: Error) => {
          cleanup();
          reject(err);
        };
        const cleanup = () => {
          client.off("connect", onConnect);
          client.off("error", onError);
        };
        client.once("connect", onConnect);
        client.once("error", onError);
      });
    },
    async subscribe(topic) {
      await new Promise<void>((resolve, reject) => {
        client.subscribe(topic, { qos: 1 }, (err) => {
          if (err) reject(err);
          else resolve();
        });
      });
    },
    onMessage(handler) {
      messageHandlers.push(handler);
    },
    onStatusChange(handler) {
      statusHandlers.push(handler);
      handler(status);
    },
    publish(topic, payload) {
      const body =
        typeof payload === "string" ? payload : JSON.stringify(payload);
      client.publish(topic, body, { qos: 1 });
    },
    async disconnect() {
      await new Promise<void>((resolve) => {
        client.end(true, {}, () => resolve());
      });
    },
  };
}
