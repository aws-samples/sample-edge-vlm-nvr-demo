import { env } from "../env";
import { useAuth } from "../store/useAuth";
import { signedFetch } from "./sigv4";

// The dashboard API requires auth on every route.
//  - /admin/* : Cognito user-pool ID token (admin console login)
//  - everything else : SigV4-signed with the SPA's Cognito *guest* credentials
//    (IAM authorizer on API Gateway). This is what stops an anonymous caller
//    from hitting the paid Bedrock / live-video / analytics routes.
function isAdmin(path: string): boolean {
  return path.startsWith("/admin/");
}

async function doFetch(
  path: string,
  method: "GET" | "PUT",
  body?: unknown,
): Promise<Response> {
  if (!env.apiBaseUrl) {
    throw new Error("VITE_API_BASE_URL not configured");
  }
  if (isAdmin(path)) {
    const token = useAuth.getState().getIdToken();
    if (!token) throw new Error("not authenticated");
    return fetch(`${env.apiBaseUrl}${path}`, {
      method,
      headers: {
        Authorization: token,
        ...(body !== undefined ? { "content-type": "application/json" } : {}),
      },
      ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    });
  }
  // Public (guest-signed) route.
  return signedFetch(path, {
    method,
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
}

export async function restGet<T>(path: string): Promise<T> {
  const res = await doFetch(path, "GET");
  if (!res.ok) {
    throw new Error(`REST ${path} ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function restPut<T>(path: string, body: unknown): Promise<T> {
  const res = await doFetch(path, "PUT", body);
  if (!res.ok) {
    let msg = `REST ${path} ${res.status}`;
    try {
      const data = await res.json();
      if (data && typeof data.error === "string") msg = `${msg} — ${data.error}`;
    } catch {
      /* non-json error body */
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}
