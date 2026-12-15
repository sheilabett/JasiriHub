import { useCallback, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { PageHeader } from "../components/ui";
import { href, useHashPath } from "../router";
import type { AdminTokens, PlatformAdmin, Scope } from "./api";
import { PlatformClient } from "./api";
import { AuditPage } from "./Audit";
import { PlatformSignIn, SetupGate } from "./Auth";
import type { SignInNotice } from "./Auth";
import { BusinessDetailPage } from "./BusinessDetail";
import { BusinessesPage } from "./Businesses";
import { PlatformContext } from "./context";

type State =
  | { status: "anonymous"; notice: SignInNotice | null }
  | { status: "authed"; admin: PlatformAdmin; scope: Scope };

const SESSION_ENDED: SignInNotice = { kind: "warning", text: "Your session has ended. Please sign in again." };

/** True for the hash paths that belong to the platform console. */
export function isPlatformPath(path: string): boolean {
  return path === "platform" || path.startsWith("platform/");
}

function Console({ admin, onSignOut, path, children }: { admin: PlatformAdmin; onSignOut(): void; path: string; children: ReactNode }) {
  const section = path.startsWith("platform/audit") ? "audit" : "businesses";
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar topbar-platform">
        <div className="topbar-title">
          <span className="brand-mark">JasiriHub platform admin</span>
          <span className="tenant-name">Restricted: administrators only</span>
        </div>
        <nav className="topbar-nav" aria-label="Platform">
          <a href={href("platform/businesses")} aria-current={section === "businesses" ? "page" : undefined}>
            Businesses
          </a>
          <a href={href("platform/audit")} aria-current={section === "audit" ? "page" : undefined}>
            Audit
          </a>
        </nav>
        <div className="topbar-user">
          <span className="user-name">{admin.email}</span>
          <button type="button" className="btn btn-secondary" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </header>
      <main id="main" className="content content-wide" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}

function Routes({ path }: { path: string }) {
  const parts = path.split("/").filter(Boolean); // ["platform", ...]
  const [, section, id] = parts;
  if (!section || section === "businesses") {
    if (id) return <BusinessDetailPage id={id} key={id} />;
    return <BusinessesPage />;
  }
  if (section === "audit") return <AuditPage />;
  return (
    <>
      <PageHeader title="Not found" />
      <p>We could not find that page.</p>
      <p>
        <a href={href("platform/businesses")}>Back to businesses</a>
      </p>
    </>
  );
}

export default function PlatformApp({ baseUrl, fetchImpl }: { baseUrl: string; fetchImpl?: typeof fetch }) {
  const [path] = useHashPath();
  const [state, setState] = useState<State>({ status: "anonymous", notice: null });
  const stateRef = useRef(state);
  stateRef.current = state;

  const api = useMemo(() => {
    const client: PlatformClient = new PlatformClient({
      baseUrl,
      ...(fetchImpl ? { fetchImpl } : {}),
      onUnauthorized() {
        client.setToken(null);
        setState({ status: "anonymous", notice: SESSION_ENDED });
      },
      onSetupRequired() {
        const current = stateRef.current;
        if (current.status === "authed") setState({ ...current, scope: "setup" });
      },
    });
    return client;
  }, [baseUrl, fetchImpl]);

  const adopt = useCallback(
    (tokens: AdminTokens) => {
      api.setToken(tokens.access_token); // memory only
      setState({ status: "authed", admin: tokens.admin, scope: tokens.scope });
    },
    [api],
  );
  const signOut = useCallback(() => {
    api.setToken(null);
    setState({ status: "anonymous", notice: null });
  }, [api]);
  const enrolled = useCallback(() => {
    // The API requires a fresh sign-in (with a code) before it issues a full-scope token.
    api.setToken(null);
    setState({
      status: "anonymous",
      notice: { kind: "success", text: "Two-step verification is on. Sign in again to continue." },
    });
  }, [api]);

  if (state.status === "anonymous") {
    return <PlatformSignIn api={api} notice={state.notice} onTokens={adopt} />;
  }
  if (state.scope === "setup") {
    return <SetupGate api={api} admin={state.admin} onTokens={adopt} onEnrolled={enrolled} onSignOut={signOut} />;
  }
  return (
    <PlatformContext.Provider value={{ api, admin: state.admin, signOut }}>
      <Console admin={state.admin} onSignOut={signOut} path={path}>
        <Routes path={path} />
      </Console>
    </PlatformContext.Provider>
  );
}
