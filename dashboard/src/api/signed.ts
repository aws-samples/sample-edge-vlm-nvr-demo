import { env } from "../env";
import { useAuth } from "../store/useAuth";

/**
 * Cognito-signed fetch helper for admin endpoints.
 * Follows same pattern as adminFetch in admin.ts.
 */
export async function fetchSigned(path: string, init?: RequestInit): Promise<Response> {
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
  return res;
}
