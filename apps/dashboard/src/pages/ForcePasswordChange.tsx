import { useState } from "react";
import type { FormEvent } from "react";
import { useAction } from "../hooks";
import { useAuthed } from "../auth/session";
import { Button, ErrorNotice, TextField } from "../components/ui";

export const PASSWORD_RULES = [
  "At least 12 characters",
  "Not your email name or an easily guessed password",
  "A mix of different characters",
];

/** Shown instead of the app while the account still has a temporary password. */
export function ForcePasswordChange() {
  const { api, profile, session } = useAuthed();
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
    const result = await action.run(() => api.auth.changePassword(current, next));
    if (result) session.applySession(result);
  };

  return (
    <main className="auth-screen">
      <div className="auth-card">
        <p className="brand-mark">JasiriHub</p>
        <form onSubmit={(e) => void submit(e)} noValidate>
          <h1>Choose a new password</h1>
          <p className="intro">
            Hello {profile.user.name}. You signed in with a temporary password, so please set your own before
            continuing.
          </p>
          <ul className="rules" aria-label="Password rules">
            {PASSWORD_RULES.map((rule) => (
              <li key={rule}>{rule}</li>
            ))}
          </ul>
          <ErrorNotice error={action.error} />
          <TextField
            label="Temporary password"
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            required
          />
          <TextField
            label="New password"
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            required
          />
          <TextField
            label="Confirm new password"
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            error={mismatch ? "The two passwords do not match." : undefined}
            required
          />
          <Button type="submit" busy={action.pending} className="wide">
            Save password and continue
          </Button>
          <Button variant="link" onClick={() => void session.logout()}>
            Sign out
          </Button>
        </form>
      </div>
    </main>
  );
}
