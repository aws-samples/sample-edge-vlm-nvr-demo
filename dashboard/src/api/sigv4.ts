import { SignatureV4 } from "@aws-sdk/signature-v4";
import { Sha256 } from "@aws-crypto/sha256-js";
import { fromCognitoIdentityPool } from "@aws-sdk/credential-providers";
import { env } from "../env";

/**
 * SigV4-signed fetch for the dashboard's IAM-authed (execute-api) routes.
 *
 * The browser-facing dashboard routes (/cameras, /street/narrative,
 * /vlm/analyze, events/counts/alerts) are protected with IAM auth so an
 * anonymous caller cannot trigger paid Bedrock calls or read live video /
 * analytics. The kiosk SPA already runs as a Cognito *guest* (unauthenticated)
 * identity for MQTT/KVS; we reuse those temporary credentials to SigV4-sign
 * these calls. The guest role is granted execute-api:Invoke on this API.
 *
 * Credentials are cached on the provider (the SDK refreshes them before
 * expiry), so this is cheap to call per request.
 */
const guestCreds = fromCognitoIdentityPool({
  clientConfig: { region: env.awsRegion },
  identityPoolId: env.cognitoIdentityPoolId,
});

function apiHost(): string {
  return new URL(env.apiBaseUrl).host;
}

export async function signedFetch(
  path: string,
  init?: { method?: string; body?: string },
): Promise<Response> {
  if (!env.apiBaseUrl) throw new Error("VITE_API_BASE_URL not configured");

  const url = new URL(`${env.apiBaseUrl}${path}`);
  const method = init?.method ?? "GET";
  const body = init?.body;

  const query: Record<string, string> = {};
  url.searchParams.forEach((v, k) => {
    query[k] = v;
  });

  const signer = new SignatureV4({
    credentials: guestCreds,
    region: env.awsRegion,
    service: "execute-api",
    sha256: Sha256,
  });

  const signed = await signer.sign({
    method,
    protocol: "https:",
    hostname: apiHost(),
    path: url.pathname,
    query,
    headers: {
      host: apiHost(),
      ...(body ? { "content-type": "application/json" } : {}),
    },
    body,
  });

  return fetch(url.toString(), {
    method,
    headers: signed.headers as Record<string, string>,
    body,
  });
}
