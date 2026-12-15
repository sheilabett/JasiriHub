import { useState } from "react";
import type { FormEvent } from "react";
import { useAuthed } from "../auth/session";
import { Button, ErrorNotice, TextField } from "../components/ui";
import { useAction } from "../hooks";
import { formatDateTime } from "../format";

const PLAN = { standard: "Standard", premium: "Premium" } as const;

/** Shown instead of the app while a business waits for approval or after its free trial ended. */
export function AccountRestricted() {
  const { api, profile, session } = useAuthed();
  const sub = profile.subscription;
  const action = useAction();
  const [reference, setReference] = useState("");
  const [saved, setSaved] = useState(false);
  const pending = sub?.restriction === "pending";

  const addReference = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await action.run(() => api.business.setPaymentReference(reference.trim()));
    if (ok) {
      setSaved(true);
      setReference("");
    }
  };

  return (
    <main className="auth-screen">
      <div className="auth-card wide-card">
        <p className="brand-mark">JasiriHub</p>
        {pending ? (
          <>
            <h1>Waiting for approval</h1>
            <p>
              Hello {profile.user.name}. <strong>{profile.tenant.name}</strong> is waiting for approval
              {sub?.plan ? ` on the ${PLAN[sub.plan]} plan` : ""}. You can sign in, but your services stay switched off
              until we approve it. We will switch them on as soon as that happens.
            </p>
            {sub?.billing_mode === "trial" ? (
              <p>Your free trial starts when we approve your account, not before.</p>
            ) : null}
            {sub?.billing_mode === "paid" && !sub.payment_reference_on_file ? (
              <form onSubmit={(e) => void addReference(e)} noValidate>
                <p>We do not have your payment reference yet. Add it so we can match your payment.</p>
                <ErrorNotice error={action.error} />
                <TextField label="Payment reference" value={reference} onChange={(e) => setReference(e.target.value)} required />
                <Button type="submit" busy={action.pending}>
                  Save payment reference
                </Button>
              </form>
            ) : null}
            {saved || (sub?.billing_mode === "paid" && sub.payment_reference_on_file) ? (
              <p role="status">Thank you, we have your payment reference and will check it when we review your account.</p>
            ) : null}
          </>
        ) : (
          <>
            <h1>Your free trial has ended</h1>
            <p>
              Hello {profile.user.name}. The free trial for <strong>{profile.tenant.name}</strong> ended
              {sub?.trial_ends_at ? ` on ${formatDateTime(sub.trial_ends_at)}` : ""}. Your information is safe. Pay for
              your plan and tell us, and we will switch your services back on.
            </p>
          </>
        )}
        <Button variant="secondary" onClick={() => void session.logout()}>
          Sign out
        </Button>
      </div>
    </main>
  );
}
