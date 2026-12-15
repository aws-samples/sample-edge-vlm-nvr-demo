import { create } from "zustand";
import {
  CognitoUserPool,
  CognitoUser,
  AuthenticationDetails,
  CognitoUserSession,
  type ICognitoUserPoolData,
} from "amazon-cognito-identity-js";
import { env } from "../env";

type AuthUser = { username: string; idToken: string; expiresAt: number };

type AuthState = {
  user: AuthUser | null;
  loading: boolean;
  error: string | null;
  newPasswordRequired: {
    cognitoUser: CognitoUser;
    userAttributes: Record<string, string>;
  } | null;
  signIn: (username: string, password: string) => Promise<void>;
  completeNewPassword: (newPassword: string) => Promise<void>;
  signOut: () => void;
  restore: () => void;
  getIdToken: () => string | null;
};

const STORAGE_KEY = "demo-nvr-admin-auth";

function poolData(): ICognitoUserPoolData | null {
  if (!env.adminUserPoolId || !env.adminUserPoolClientId) return null;
  return {
    UserPoolId: env.adminUserPoolId,
    ClientId: env.adminUserPoolClientId,
  };
}

function sessionToUser(username: string, session: CognitoUserSession): AuthUser {
  const idToken = session.getIdToken();
  return {
    username,
    idToken: idToken.getJwtToken(),
    expiresAt: idToken.getExpiration() * 1000,
  };
}

export const useAuth = create<AuthState>((set, get) => ({
  user: null,
  loading: false,
  error: null,
  newPasswordRequired: null,

  restore: () => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw) as AuthUser;
      if (parsed.expiresAt > Date.now() + 60_000) {
        set({ user: parsed });
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      /* ignore */
    }
  },

  signIn: async (username, password) => {
    const pd = poolData();
    if (!pd) {
      set({ error: "VITE_ADMIN_USER_POOL_ID / _CLIENT_ID not configured" });
      return;
    }
    set({ loading: true, error: null, newPasswordRequired: null });
    const pool = new CognitoUserPool(pd);
    const cognitoUser = new CognitoUser({ Username: username, Pool: pool });
    const details = new AuthenticationDetails({
      Username: username,
      Password: password,
    });
    await new Promise<void>((resolve) => {
      cognitoUser.authenticateUser(details, {
        onSuccess: (session) => {
          const user = sessionToUser(username, session);
          localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
          set({ user, loading: false });
          resolve();
        },
        onFailure: (err) => {
          set({
            loading: false,
            error: err.message ?? String(err) ?? "sign-in failed",
          });
          resolve();
        },
        newPasswordRequired: (userAttributes) => {
          // Cognito rejects any attribute that was already set during admin-create-user
          // (including `email`). The user has nothing new to provide, so pass {}.
          void userAttributes;
          set({
            loading: false,
            newPasswordRequired: { cognitoUser, userAttributes: {} },
          });
          resolve();
        },
      });
    });
  },

  completeNewPassword: async (newPassword) => {
    const state = get();
    if (!state.newPasswordRequired) {
      set({ error: "no pending password challenge" });
      return;
    }
    const { cognitoUser, userAttributes } = state.newPasswordRequired;
    set({ loading: true, error: null });
    await new Promise<void>((resolve) => {
      cognitoUser.completeNewPasswordChallenge(newPassword, userAttributes, {
        onSuccess: (session) => {
          const user = sessionToUser(
            cognitoUser.getUsername(),
            session as CognitoUserSession,
          );
          localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
          set({
            user,
            loading: false,
            newPasswordRequired: null,
          });
          resolve();
        },
        onFailure: (err) => {
          set({
            loading: false,
            error: err.message ?? String(err) ?? "set-password failed",
          });
          resolve();
        },
      });
    });
  },

  signOut: () => {
    localStorage.removeItem(STORAGE_KEY);
    set({ user: null, error: null, newPasswordRequired: null });
  },

  getIdToken: () => {
    const u = get().user;
    if (!u) return null;
    if (u.expiresAt < Date.now() + 30_000) {
      localStorage.removeItem(STORAGE_KEY);
      set({ user: null });
      return null;
    }
    return u.idToken;
  },
}));
