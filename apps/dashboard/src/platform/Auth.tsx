import { useState } from "react";
import type { FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { ApiError } from "../api/errors";
import { useAction } from "../hooks";
import { Button, ErrorNotice, Notice, TextField } from "../components/ui";
import { PASSWORD_RULES } from "../pages/ForcePasswordChange";
import type { AdminTokens, LoginResult, PlatformAdmin, PlatformClient } from "./api";

export interface SignInNotice {
  kind: "success" | "warning";
  text: string;
}

function disabledMessage(error: unknown): unknown {
  if (error instanceof ApiError && error.status === 503) {
    return new ApiError({
      status: 503,
      code: error.code,
      message: "The platform console is not enabled on this server.",
      ...(error.requestId ? { requestId: error.requestId } : {}),
    });
  }
  return error;
}

export function PlatformSignIn({
  api,
  notice,
  onTokens,
}: {
  api: PlatformClient;
  notice: SignInNotice | null;
  onTokens(tokens: AdminTokens): void;
}) {
  const action = useAction();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);

  const submitCredentials = async (event: FormEvent) => {
    event.preventDefault();
    const result: LoginResult | undefined = await action.run(() => api.login(email.trim(), password));
    if (!result) return;
    setPassword("");
    if ("mfa_required" in result) setMfaToken(result.mfa_token);
    else onTokens(result);
  };
  const submitCode = async (event: FormEvent) => {
    event.preventDefault();
    if (!mfaToken) return;
    const result = await action.run(() => api.verifyMfa(mfaToken, code.trim()));
    if (!result) return;
    setCode("");
    setMfaToken(null);
    onTokens(result);
  };
  const error = action.error ? disabledMessage(action.error) : null;

  return (
    <main className="auth-screen">
      <div className="auth-card auth-card-platform">
        <p className="brand-mark">JasiriHub platform admin</p>
        {mfaToken ? (
          <form onSubmit={(e) => void submitCode(e)} noValidate>
            <h1>Two-step verification</h1>
            <p className="intro">Enter the 6-digit code from your authenticator app.</p>
            <ErrorNotice error={error} />
            <TextField
              label="Verification code"
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              maxLength={10}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
            <Button type="submit" busy={action.pending} className="wide">
              Verify and sign in
            </Button>
            <Button
              variant="link"
              onClick={() => {
                action.clearError();
                setMfaToken(null);
                setCode("");
              }}
            >
              Start again
            </Button>
          </form>
        ) : (
          <form onSubmit={(e) => void submitCredentials(e)} noValidate>
            <h1>Platform sign-in</h1>
            <p className="intro">For JasiriHub platform administrators only.</p>
            {notice ? <Notice kind={notice.kind}>{notice.text}</Notice> : null}
            <ErrorNotice error={error} />
            <TextField
              label="Email"
              type="email"
              autoComplete="username"
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <TextField
              label="Password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <Button type="submit" busy={action.pending} className="wide">
              Sign in
            </Button>
          </form>
        )}
      </div>
    </main>
  );
}

// ---- setup gate: new password, then two-step verification, before anything else is reachable --------
function ChangePasswordStep({
  api,
  admin,
  onTokens,
}: {
  api: PlatformClient;
  admin: PlatformAdmin;
  onTokens(tokens: AdminTokens): void;
}) {
  const action = useAction();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [mismatch, setMismatch] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (next !== confirm) {
      setMismatch(true);
      return;
    }
    setMismatch(false);
    const result = await action.run(() => api.changePassword(current, next));
    if (result) {
      setCurrent("");
      setNext("");
      setConfirm("");
      onTokens(result); // replaces the in-memory token
    }
  };

  return (
    <section className="panel" aria-labelledby="setup-pw-title">
      <h2 id="setup-pw-title">Step 1: choose your own password</h2>
      <p>
        You signed in with a temporary password{admin.email ? ` (${admin.email})` : ""}. Choose a new one to continue.
      </p>
      <ul className="rules" aria-label="Password rules">
        {PASSWORD_RULES.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Current (temporary) password" type="password" autoComplete="current-password" value={current}
          onChange={(e) => setCurrent(e.target.value)} required />
        <TextField label="New password" type="password" autoComplete="new-password" value={next}
          onChange={(e) => setNext(e.target.value)} required />
        <TextField label="Confirm new password" type="password" autoComplete="new-password" value={confirm}
          error={mismatch ? "The two passwords do not match." : undefined}
          onChange={(e) => setConfirm(e.target.value)} required />
        <Button type="submit" busy={action.pending}>
          Change password
        </Button>
      </form>
    </section>
  );
}

function EnrolStep({ api, onEnrolled }: { api: PlatformClient; onEnrolled(): void }) {
  const setupAction = useAction();
  const enableAction = useAction();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");

  const start = async () => {
    const result = await setupAction.run(() => api.mfaSetup());
    if (result) setSetup(result);
  };
  const enable = async (event: FormEvent) => {
    event.preventDefault();
    const result = await enableAction.run(() => api.mfaEnable(code.trim()));
    if (result) {
      setSetup(null); // the secret is not shown again once confirmed
      setCode("");
      onEnrolled();
    }
  };

  return (
    <section className="panel" aria-labelledby="setup-mfa-title">
      <h2 id="setup-mfa-title">Step 2: turn on two-step verification</h2>
      <p>Platform administrators must use two-step verification. Nothing else is available until it is on.</p>
      {setup ? (
        <form className="form" onSubmit={(e) => void enable(e)} noValidate>
          <p>
            Scan this code with an authenticator app (Google Authenticator, Microsoft Authenticator, Authy…), then
            enter the 6-digit code it shows.
          </p>
          <div className="qr" aria-label="QR code for your authenticator app">
            <QRCodeSVG value={setup.otpauth_uri} size={176} marginSize={2} />
          </div>
          <p className="hint">
            Cannot scan? Enter this key manually: <code>{setup.secret}</code>
          </p>
          <ErrorNotice error={enableAction.error} />
          <TextField label="6-digit code" inputMode="numeric" autoComplete="one-time-code" maxLength={10} value={code}
            onChange={(e) => setCode(e.target.value)} required />
          <Button type="submit" busy={enableAction.pending}>
            Confirm and turn on
          </Button>
        </form>
      ) : (
        <>
          <ErrorNotice error={setupAction.error} />
          <Button busy={setupAction.pending} onClick={() => void start()}>
            Set up two-step verification
          </Button>
        </>
      )}
    </section>
  );
}

export function SetupGate({
  api,
  admin,
  onTokens,
  onEnrolled,
  onSignOut,
}: {
  api: PlatformClient;
  admin: PlatformAdmin;
  onTokens(tokens: AdminTokens): void;
  onEnrolled(): void;
  onSignOut(): void;
}) {
  return (
    <div className="shell">
      <header className="topbar topbar-platform">
        <div className="topbar-title">
          <span className="brand-mark">JasiriHub platform admin</span>
          <span className="tenant-name">Account setup</span>
        </div>
        <div className="topbar-user">
          <span className="user-name">{admin.email}</span>
          <button type="button" className="btn btn-secondary" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </header>
      <main id="main" className="content" tabIndex={-1}>
        <h1>Finish setting up your account</h1>
        <Notice kind="warning">The console stays locked until both steps below are done.</Notice>
        {admin.must_change_password ? (
          <ChangePasswordStep api={api} admin={admin} onTokens={onTokens} />
        ) : !admin.mfa_enabled ? (
          <EnrolStep api={api} onEnrolled={onEnrolled} />
        ) : (
          <Notice kind="info">Your account is set up. Sign in again to continue.</Notice>
        )}
      </main>
    </div>
  );
}
