import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ApiClient } from "../api/client";
import type { TokenStore } from "../api/client";
import { createApi } from "../api/endpoints";
import type { Api } from "../api/endpoints";
import type { AuthSuccess, Profile } from "../api/types";
import { errorMessage } from "../api/errors";
import { capabilities } from "../permissions";
import type { Capabilities } from "../permissions";

export type SessionState =
  | { status: "loading" }
  | { status: "anonymous"; notice?: string }
  | { status: "mfa"; mfaToken: string }
  | { status: "authenticated"; profile: Profile };

interface SessionContextValue {
  state: SessionState;
  api: Api;
  login(email: string, password: string): Promise<void>;
  verifyMfa(code: string): Promise<void>;
  cancelMfa(): void;
  /** Adopt tokens returned by an API call (for example after changing the password). */
  applySession(session: AuthSuccess): void;
  refreshProfile(): Promise<void>;
  logout(): Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function toProfile(session: AuthSuccess): Profile {
  return {
    user: session.user,
    tenant: session.tenant,
    role: session.role,
    must_change_password: session.must_change_password,
    services: session.services,
    ...(session.subscription ? { subscription: session.subscription } : {}),
  };
}

interface ProviderProps {
  baseUrl: string;
  store: TokenStore;
  fetchImpl?: typeof fetch;
  children: ReactNode;
}

export function SessionProvider({ baseUrl, store, fetchImpl, children }: ProviderProps) {
  const [state, setState] = useState<SessionState>({ status: "loading" });
  const stateRef = useRef(state);
  stateRef.current = state;

  const client = useMemo(
    () =>
      new ApiClient({
        baseUrl,
        store,
        fetchImpl,
        onSession: (session) => setState({ status: "authenticated", profile: toProfile(session) }),
        onSignedOut: () => setState({ status: "anonymous", notice: "Your session has ended. Please sign in again." }),
      }),
    [baseUrl, store, fetchImpl],
  );
  const api = useMemo(() => createApi(client), [client]);

  useEffect(() => {
    let cancelled = false;
    client
      .restore()
      .then((session) => {
        if (cancelled) return;
        setState(session ? { status: "authenticated", profile: toProfile(session) } : { status: "anonymous" });
      })
      .catch((error: unknown) => {
        if (!cancelled) setState({ status: "anonymous", notice: errorMessage(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [client]);

  const applySession = useCallback(
    (session: AuthSuccess) => {
      client.adopt(session);
      setState({ status: "authenticated", profile: toProfile(session) });
    },
    [client],
  );

  const value = useMemo<SessionContextValue>(
    () => ({
      state,
      api,
      async login(email, password) {
        const result = await api.auth.login(email, password);
        if ("mfa_required" in result) setState({ status: "mfa", mfaToken: result.mfa_token });
        else applySession(result);
      },
      async verifyMfa(code) {
        const current = stateRef.current;
        if (current.status !== "mfa") return;
        applySession(await api.auth.verifyMfa(current.mfaToken, code));
      },
      cancelMfa() {
        setState({ status: "anonymous" });
      },
      applySession,
      async refreshProfile() {
        const profile = await api.auth.me();
        setState({ status: "authenticated", profile });
      },
      async logout() {
        await client.logout();
        setState({ status: "anonymous" });
      },
    }),
    [state, api, client, applySession],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}

/** For screens that only render when signed in. */
export function useAuthed(): { api: Api; profile: Profile; can: Capabilities; session: SessionContextValue } {
  const session = useSession();
  if (session.state.status !== "authenticated") throw new Error("useAuthed outside an authenticated session");
  const { profile } = session.state;
  return { api: session.api, profile, can: capabilities(profile.role), session };
}
