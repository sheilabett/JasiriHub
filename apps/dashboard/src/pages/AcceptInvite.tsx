import { useState } from "react";
import type { FormEvent } from "react";
import { PASSWORD_RULES } from "./ForcePasswordChange";
import { Button, TextField } from "../components/ui";
import { href } from "../router";

/** Public page opened from an owner's invitation link: choose a first password, then sign in. */
export function AcceptInvitePage({
  token,
  baseUrl,
  fetchImpl = (...args) => fetch(...args),
}: {
  token: string;
  baseUrl: string;
  fetchImpl?: typeof fetch;
}) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (password !== confirm) {
      setProblem("The two passwords do not match.");
      return;
    }
    setProblem(null);
    setBusy(true);
    try {
      const response = await fetchImpl(`${baseUrl}/api/v1/auth/invite/accept`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, new_password: password }),
      });
      if (response.status === 204) {
        setDone(true);
        return;
      }
      const body = (await response.json().catch(() => ({}))) as { detail?: string };
      setProblem(body.detail ?? "Something went wrong. Please try again.");
    } catch {
      setProblem("Could not reach the service. Check your connection and try again.");
    } finally {
      setBusy(false);
    }
  };

  if (done) {
    return (
      <main className="auth-screen">
        <div className="auth-card">
          <p className="brand-mark">JasiriHub</p>
          <h1>Password saved</h1>
          <p>Your account is ready. Sign in with your email and the password you just chose.</p>
          <a className="button" href={href("")}>
            Go to sign in
          </a>
        </div>
      </main>
    );
  }
  return (
    <main className="auth-screen">
      <div className="auth-card">
        <p className="brand-mark">JasiriHub</p>
        <form onSubmit={(e) => void submit(e)} noValidate>
          <h1>Welcome to JasiriHub</h1>
          <p className="intro">Choose a password to finish setting up your account.</p>
          <ul className="rules" aria-label="Password rules">
            {PASSWORD_RULES.map((rule) => (
              <li key={rule}>{rule}</li>
            ))}
          </ul>
          {problem ? (
            <p className="error" role="alert">
              {problem}
            </p>
          ) : null}
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            required
          />
          <Button type="submit" busy={busy}>
            Save password
          </Button>
        </form>
      </div>
    </main>
  );
}

/** `invite/<token>` -> the token, otherwise null. */
export function inviteTokenFromPath(path: string): string | null {
  const match = /^invite\/([A-Za-z0-9_-]{20,200})\/?$/.exec(path);
  return match ? match[1]! : null;
}
