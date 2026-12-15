import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Button, TextField } from "../components/ui";
import { href } from "../router";

interface PlanInfo {
  key: "standard" | "premium";
  label: string;
  description: string;
  price: string;
  services: string[];
}

interface PlansResponse {
  plans: PlanInfo[];
  payment_instructions: string;
  trial_hours: number;
}

/** Public page: a business creates its own account, which then waits for the administrator's approval. */
export function SignupPage({
  baseUrl,
  fetchImpl = (...args) => fetch(...args),
}: {
  baseUrl: string;
  fetchImpl?: typeof fetch;
}) {
  const [info, setInfo] = useState<PlansResponse | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [businessName, setBusinessName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [plan, setPlan] = useState<"standard" | "premium">("standard");
  const [mode, setMode] = useState<"trial" | "paid">("trial");
  const [reference, setReference] = useState("");
  const [website, setWebsite] = useState(""); // honeypot: real visitors never see or fill it
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    let live = true;
    fetchImpl(`${baseUrl}/api/v1/signup/plans`)
      .then((r) => (r.ok ? (r.json() as Promise<PlansResponse>) : Promise.reject(new Error("plans"))))
      .then((body) => live && setInfo(body))
      .catch(() => live && setLoadError(true));
    return () => {
      live = false;
    };
  }, [baseUrl, fetchImpl]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (password !== confirm) {
      setProblem("The two passwords do not match.");
      return;
    }
    setProblem(null);
    setBusy(true);
    try {
      const response = await fetchImpl(`${baseUrl}/api/v1/signup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          business_name: businessName,
          owner_name: ownerName,
          owner_email: email,
          ...(phone.trim() ? { owner_phone: phone.trim() } : {}),
          password,
          plan,
          mode,
          ...(mode === "paid" ? { payment_reference: reference } : {}),
          website,
        }),
      });
      if (response.status === 201) {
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
          <h1>Thank you</h1>
          <p>
            We received your request for <strong>{businessName}</strong>. We will review it and switch your services
            on once it is approved. You can sign in now to see where it stands.
          </p>
          <a className="button" href={href("")}>
            Go to sign in
          </a>
        </div>
      </main>
    );
  }

  return (
    <main className="auth-screen">
      <div className="auth-card wide-card">
        <p className="brand-mark">JasiriHub</p>
        <form onSubmit={(e) => void submit(e)} noValidate>
          <h1>Create your business account</h1>
          <p className="intro">
            Choose a plan, pay or try it free for {info ? Math.round(info.trial_hours) : 24} hours, and we will activate
            your account after a quick review.
          </p>
          {loadError ? (
            <p className="error" role="alert">
              Plans could not be loaded. Please refresh the page.
            </p>
          ) : null}
          {problem ? (
            <p className="error" role="alert">
              {problem}
            </p>
          ) : null}

          <TextField label="Business name" value={businessName} onChange={(e) => setBusinessName(e.target.value)} required />
          <TextField label="Your full name" value={ownerName} onChange={(e) => setOwnerName(e.target.value)} required />
          <TextField label="Your email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <TextField
            label="Your mobile number"
            type="tel"
            value={phone}
            placeholder="+254712345678"
            hint="With the country code."
            onChange={(e) => setPhone(e.target.value)}
          />

          <fieldset className="fieldset">
            <legend>Choose a plan</legend>
            {info?.plans.map((p) => (
              <label key={p.key} className="check">
                <input type="radio" name="plan" value={p.key} checked={plan === p.key} onChange={() => setPlan(p.key)} />
                <span>
                  <strong>{p.label}</strong>
                  {p.price ? ` · ${p.price}` : ""}
                  <small className="block">{p.description}</small>
                  <small className="block">Includes: {p.services.join(", ")}</small>
                </span>
              </label>
            ))}
          </fieldset>

          <fieldset className="fieldset">
            <legend>How would you like to start?</legend>
            <label className="check">
              <input type="radio" name="mode" value="trial" checked={mode === "trial"} onChange={() => setMode("trial")} />
              <span>
                <strong>Start a free trial</strong>
                <small className="block">
                  Free for {info?.trial_hours ?? 24} hours from the time we approve your account. After that you need to
                  pay to keep using it.
                </small>
              </span>
            </label>
            <label className="check">
              <input type="radio" name="mode" value="paid" checked={mode === "paid"} onChange={() => setMode("paid")} />
              <span>
                <strong>Pay now</strong>
                <small className="block">Pay first and we activate your plan when we confirm the payment.</small>
              </span>
            </label>
          </fieldset>

          {mode === "paid" ? (
            <div className="panel">
              {info?.payment_instructions ? (
                <p style={{ whiteSpace: "pre-wrap" }}>{info.payment_instructions}</p>
              ) : (
                <p>We will tell you how to pay once you submit. You can add your payment reference later.</p>
              )}
              <TextField
                label="Payment reference"
                value={reference}
                hint="The code in your payment confirmation message."
                onChange={(e) => setReference(e.target.value)}
                required
              />
            </div>
          ) : null}

          <TextField label="Choose a password" type="password" autoComplete="new-password" value={password}
            hint="At least 6 characters and one capital letter." onChange={(e) => setPassword(e.target.value)} required />
          <TextField label="Confirm password" type="password" autoComplete="new-password" value={confirm}
            onChange={(e) => setConfirm(e.target.value)} required />
          <div aria-hidden="true" style={{ position: "absolute", left: "-9999px" }}>
            <label>
              Leave this empty
              <input tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
            </label>
          </div>
          <Button type="submit" busy={busy} className="wide">
            Create account
          </Button>
          <p className="hint">
            Already have an account? <a href={href("")}>Sign in</a>
          </p>
        </form>
      </div>
    </main>
  );
}
