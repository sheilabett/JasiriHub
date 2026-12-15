import { useState } from "react";
import type { FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { useAction } from "../hooks";
import { useAuthed } from "../auth/session";
import type { MfaSetup } from "../api/types";
import { Button, ErrorNotice, Notice, PageHeader, TextField } from "../components/ui";
import { PASSWORD_RULES } from "./ForcePasswordChange";

function ChangePassword() {
  const { api, session } = useAuthed();
  const action = useAction();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setDone(false);
    if (next !== confirm) {
      setMismatch(true);
      return;
    }
    setMismatch(false);
    const result = await action.run(() => api.auth.changePassword(current, next));
    if (result) {
      session.applySession(result);
      setCurrent("");
      setNext("");
      setConfirm("");
      setDone(true);
    }
  };

  return (
    <section className="panel" aria-labelledby="pw-title">
      <h2 id="pw-title">Change password</h2>
      <p className="hint">Changing it signs you out on every other device.</p>
      <ul className="rules" aria-label="Password rules">
        {PASSWORD_RULES.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        {done ? <Notice kind="success">Password changed.</Notice> : null}
        <TextField label="Current password" type="password" autoComplete="current-password" value={current}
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

function TwoStep() {
  const { api, profile, session } = useAuthed();
  const setupAction = useAction();
  const enableAction = useAction();
  const disableAction = useAction();
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [disableCode, setDisableCode] = useState("");

  const start = async () => {
    const result = await setupAction.run(() => api.auth.mfaSetup());
    if (result) setSetup(result);
  };
  const enable = async (event: FormEvent) => {
    event.preventDefault();
    const result = await enableAction.run(() => api.auth.mfaEnable(code.trim()));
    if (result) {
      setSetup(null); // the secret is no longer shown once it has been confirmed
      setCode("");
      await session.refreshProfile();
    }
  };
  const disable = async (event: FormEvent) => {
    event.preventDefault();
    const result = await disableAction.run(() => api.auth.mfaDisable(password, disableCode.trim()));
    if (result) {
      setPassword("");
      setDisableCode("");
      await session.refreshProfile();
    }
  };

  return (
    <section className="panel" aria-labelledby="mfa-title">
      <h2 id="mfa-title">Two-step verification</h2>
      {profile.user.mfa_enabled ? (
        <form className="form" onSubmit={(e) => void disable(e)} noValidate>
          <Notice kind="success">Two-step verification is on for your account.</Notice>
          <p className="hint">To turn it off, confirm your password and a current code.</p>
          <ErrorNotice error={disableAction.error} />
          <TextField label="Password" type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} required />
          <TextField label="Authenticator code" inputMode="numeric" autoComplete="one-time-code" value={disableCode}
            onChange={(e) => setDisableCode(e.target.value)} required />
          <Button type="submit" variant="danger" busy={disableAction.pending}>
            Turn off two-step verification
          </Button>
        </form>
      ) : setup ? (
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
          <div className="row">
            <Button type="submit" busy={enableAction.pending}>
              Confirm and turn on
            </Button>
            <Button variant="link" onClick={() => setSetup(null)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <>
          <p>Add a second step to sign-in so a stolen password alone is not enough. Recommended for owners.</p>
          <ErrorNotice error={setupAction.error} />
          <Button busy={setupAction.pending} onClick={() => void start()}>
            Set up two-step verification
          </Button>
        </>
      )}
    </section>
  );
}

export function SecurityPage() {
  return (
    <>
      <PageHeader title="Security" intro="Protect your account." />
      <div className="stack">
        <ChangePassword />
        <TwoStep />
      </div>
    </>
  );
}
