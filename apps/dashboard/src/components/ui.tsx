import { useEffect, useId, useRef } from "react";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { ApiError, errorMessage } from "../api/errors";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "link";
  busy?: boolean;
};

export function Button({ variant = "primary", busy = false, disabled, children, className = "", ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`btn btn-${variant} ${className}`.trim()}
    >
      {busy ? "Please wait…" : children}
    </button>
  );
}

interface FieldShell {
  label: string;
  error?: string | undefined;
  hint?: string | undefined;
}

export function TextField({
  label,
  error,
  hint,
  ...input
}: FieldShell & Omit<InputHTMLAttributes<HTMLInputElement>, "id">) {
  const id = useId();
  const describedBy = [error ? `${id}-err` : null, hint ? `${id}-hint` : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input} />
      {hint ? <small id={`${id}-hint`} className="hint">{hint}</small> : null}
      {error ? <small id={`${id}-err`} className="field-error">{error}</small> : null}
    </div>
  );
}

export function TextAreaField({
  label,
  error,
  hint,
  ...input
}: FieldShell & Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id">) {
  const id = useId();
  const describedBy = [error ? `${id}-err` : null, hint ? `${id}-hint` : null].filter(Boolean).join(" ") || undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea id={id} rows={3} aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...input} />
      {hint ? <small id={`${id}-hint`} className="hint">{hint}</small> : null}
      {error ? <small id={`${id}-err`} className="field-error">{error}</small> : null}
    </div>
  );
}

export function SelectField({
  label,
  error,
  hint,
  children,
  ...input
}: FieldShell & Omit<SelectHTMLAttributes<HTMLSelectElement>, "id">) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} aria-invalid={error ? true : undefined} {...input}>
        {children}
      </select>
      {hint ? <small className="hint">{hint}</small> : null}
      {error ? <small className="field-error">{error}</small> : null}
    </div>
  );
}

export function CheckField({
  label,
  hint,
  ...input
}: { label: string; hint?: string } & Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type">) {
  const id = useId();
  return (
    <div className="field field-check">
      <input id={id} type="checkbox" {...input} />
      <label htmlFor={id}>
        {label}
        {hint ? <small className="hint">{hint}</small> : null}
      </label>
    </div>
  );
}

/** Shows an API/network error politely, with the request id in small print for support. */
export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  const requestId = error instanceof ApiError ? error.requestId : undefined;
  return (
    <div className="notice notice-error" role="alert">
      <span>{errorMessage(error)}</span>
      {requestId ? <small className="request-id">Reference: {requestId}</small> : null}
    </div>
  );
}

export function Notice({ kind = "info", children }: { kind?: "info" | "success" | "warning"; children: ReactNode }) {
  return (
    <div className={`notice notice-${kind}`} role={kind === "warning" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p className="loading" role="status" aria-live="polite">
      {label}
    </p>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children ? <p>{children}</p> : null}
    </div>
  );
}

export function Badge({ tone = "neutral", children }: { tone?: "neutral" | "good" | "warn" | "off"; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: string; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {intro ? <p className="intro">{intro}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </div>
  );
}

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

/** Accessible modal: labelled, closes on Escape, keeps focus inside, returns focus to the opener. */
export function Dialog({ title, onClose, children }: { title: string; onClose(): void; children: ReactNode }) {
  const titleId = useId();
  const ref = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const node = ref.current;
    const first = node?.querySelector<HTMLElement>(FOCUSABLE);
    (first ?? node)?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab" || !node) return;
      const items = Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const firstItem = items[0] as HTMLElement;
      const lastItem = items[items.length - 1] as HTMLElement;
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
  }, []);

  return (
    <div className="dialog-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} ref={ref}>
        <div className="dialog-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
            ×
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** One-time display of a temporary password. Held in component state only, never stored. */
export function TempPasswordPanel({ email, password, onDismiss }: { email: string; password: string; onDismiss(): void }) {
  const copied = useRef<HTMLSpanElement>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password);
      if (copied.current) copied.current.textContent = "Copied";
    } catch {
      if (copied.current) copied.current.textContent = "Copy failed: select the password and copy it manually";
    }
  };
  return (
    <div className="temp-password" role="alert">
      <strong>Temporary password for {email}</strong>
      <p>Share it with them privately. It is shown only once and they must change it when they first sign in.</p>
      <code aria-label="Temporary password">{password}</code>
      <div className="row">
        <Button variant="secondary" onClick={() => void copy()}>
          Copy password
        </Button>
        <Button variant="link" onClick={onDismiss}>
          I have noted it, dismiss
        </Button>
        <span ref={copied} className="hint" role="status" />
      </div>
    </div>
  );
}

export interface InviteInfo {
  name: string;
  email: string;
  phone: string | null;
  url: string;
  message: string;
  emailStatus: "sent" | "not_configured" | "rejected" | "failed";
  expiresAt: string | null;
}

const EMAIL_NOTE: Record<InviteInfo["emailStatus"], string> = {
  sent: "An email with this link was sent to them.",
  not_configured: "Email is not set up yet, so nothing was emailed. Share the link another way below.",
  rejected: "The email service refused to send it (a sending domain is probably not verified yet). Share the link another way below.",
  failed: "The email could not be sent just now. Share the link another way below.",
};

/** WhatsApp "click to chat": opens the administrator's own WhatsApp with the message filled in. */
export function whatsappLink(phone: string, message: string): string {
  return `https://wa.me/${phone.replace(/\D/g, "")}?text=${encodeURIComponent(message)}`;
}

/** One-time display of an invitation link. Held in component state only, never stored. */
export function InvitePanel({ invite, onDismiss }: { invite: InviteInfo; onDismiss(): void }) {
  const copied = useRef<HTMLSpanElement>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(invite.url);
      if (copied.current) copied.current.textContent = "Copied";
    } catch {
      if (copied.current) copied.current.textContent = "Copy failed: select the link and copy it manually";
    }
  };
  const mailto = `mailto:${invite.email}?subject=${encodeURIComponent("Your JasiriHub account")}&body=${encodeURIComponent(invite.message)}`;
  return (
    <div className="temp-password" role="alert">
      <strong>Invitation for {invite.name}</strong>
      <p>
        {EMAIL_NOTE[invite.emailStatus]} The link works once, lets them choose their own password, and expires
        in 48 hours. It is shown only now.
      </p>
      <code aria-label="Invitation link">{invite.url}</code>
      <div className="row">
        <Button variant="secondary" onClick={() => void copy()}>
          Copy link
        </Button>
        {invite.phone ? (
          <a className="button secondary" href={whatsappLink(invite.phone, invite.message)} target="_blank" rel="noreferrer noopener">
            Send via WhatsApp
          </a>
        ) : null}
        <a className="button secondary" href={mailto}>
          Send by email
        </a>
        <Button variant="link" onClick={onDismiss}>
          I have shared it, dismiss
        </Button>
        <span ref={copied} className="hint" role="status" />
      </div>
    </div>
  );
}

export function ConfirmDialog({
  title,
  message,
  confirmLabel,
  onConfirm,
  onClose,
  busy,
  error,
}: {
  title: string;
  message: string;
  confirmLabel: string;
  onConfirm(): void;
  onClose(): void;
  busy: boolean;
  error: unknown;
}) {
  return (
    <Dialog title={title} onClose={onClose}>
      <p>{message}</p>
      <ErrorNotice error={error} />
      <div className="row">
        <Button variant="danger" busy={busy} onClick={onConfirm}>
          {confirmLabel}
        </Button>
        <Button variant="link" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </Dialog>
  );
}

export function LoadMore({ next, busy, onClick }: { next: string | null; busy: boolean; onClick(): void }) {
  if (!next) return null;
  return (
    <div className="load-more">
      <Button variant="secondary" busy={busy} onClick={onClick}>
        Load more
      </Button>
    </div>
  );
}
