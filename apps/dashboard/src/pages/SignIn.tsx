import { useState } from "react";
import type { FormEvent } from "react";
import { useAction } from "../hooks";
import { useSession } from "../auth/session";
import { Button, ErrorNotice, Notice, TextField } from "../components/ui";
import { href } from "../router";

export function SignIn() {
  const { state, login, verifyMfa, cancelMfa } = useSession();
  const action = useAction();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");

  const submitCredentials = (event: FormEvent) => {
    event.preventDefault();
    void action.run(() => login(email.trim(), password));
  };
  const submitCode = (event: FormEvent) => {
    event.preventDefault();
    void action.run(() => verifyMfa(code.trim()));
  };

  return (
    <main className="auth-screen">
      <div className="auth-card">
        <p className="brand-mark">JasiriHub</p>
        {state.status === "mfa" ? (
          <form onSubmit={submitCode} noValidate>
            <h1>Two-step verification</h1>
            <p className="intro">Enter the 6-digit code from your authenticator app.</p>
            <ErrorNotice error={action.error} />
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
                cancelMfa();
              }}
            >
              Use a different account
            </Button>
          </form>
        ) : (
          <form onSubmit={submitCredentials} noValidate>
            <h1>Sign in</h1>
            <p className="intro">Manage your catalogue, assistant and orders setup.</p>
            {state.status === "anonymous" && state.notice ? <Notice kind="warning">{state.notice}</Notice> : null}
            <ErrorNotice error={action.error} />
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
            <p className="hint">Forgotten your password? Ask your business owner to reset it.</p>
            <p className="hint">
              New to JasiriHub? <a href={href("signup")}>Create a business account</a>
            </p>
          </form>
        )}
      </div>
    </main>
  );
}
