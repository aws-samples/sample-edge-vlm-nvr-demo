import { useState } from "react";
import { useAuth } from "../../store/useAuth";
import { env } from "../../env";

export function LoginForm() {
  const signIn = useAuth((s) => s.signIn);
  const completeNewPassword = useAuth((s) => s.completeNewPassword);
  const loading = useAuth((s) => s.loading);
  const error = useAuth((s) => s.error);
  const newPasswordRequired = useAuth((s) => s.newPasswordRequired);

  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const configured = env.adminUserPoolId && env.adminUserPoolClientId;

  return (
    <div className="w-96 rounded-lg border border-slate-700 bg-panel-bg p-6 space-y-4">
      <div className="font-display text-lg uppercase tracking-widest text-panel-accent">
        Admin sign-in
      </div>
      {!configured && (
        <div className="text-xs text-red-400 border border-red-900 bg-red-950/40 rounded p-2">
          VITE_ADMIN_USER_POOL_ID / VITE_ADMIN_USER_POOL_CLIENT_ID 가 빈 값입니다. 배포 후 env 주입 필요.
        </div>
      )}
      {!newPasswordRequired ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            signIn(username, password);
          }}
          className="space-y-3"
        >
          <label className="block text-xs text-slate-400">
            Username
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1 w-full rounded bg-slate-900 border border-slate-700 px-3 py-2 text-slate-100"
              autoComplete="username"
            />
          </label>
          <label className="block text-xs text-slate-400">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded bg-slate-900 border border-slate-700 px-3 py-2 text-slate-100"
              autoComplete="current-password"
            />
          </label>
          <button
            type="submit"
            disabled={loading || !configured}
            className="w-full bg-panel-accent text-panel-bg font-display uppercase text-sm tracking-widest py-2 rounded disabled:opacity-40"
          >
            {loading ? "…" : "Sign in"}
          </button>
        </form>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            completeNewPassword(newPassword);
          }}
          className="space-y-3"
        >
          <div className="text-xs text-slate-400">
            First login — set a permanent password.
          </div>
          <label className="block text-xs text-slate-400">
            New password (min 10 chars, upper+lower+digit)
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="mt-1 w-full rounded bg-slate-900 border border-slate-700 px-3 py-2 text-slate-100"
              autoComplete="new-password"
            />
          </label>
          <button
            type="submit"
            disabled={loading}
            className="w-full bg-panel-accent text-panel-bg font-display uppercase text-sm tracking-widest py-2 rounded disabled:opacity-40"
          >
            {loading ? "…" : "Set password"}
          </button>
        </form>
      )}
      {error && (
        <div className="text-xs text-red-400 border border-red-900 bg-red-950/40 rounded p-2">
          {error}
        </div>
      )}
    </div>
  );
}
