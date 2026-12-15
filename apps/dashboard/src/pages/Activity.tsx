import { useEffect, useState } from "react";
import { useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { AuditEntry } from "../api/types";
import { Badge, Empty, ErrorNotice, Loading, LoadMore, PageHeader, SelectField } from "../components/ui";
import { formatDateTime, titleCase } from "../format";

const ACTIONS = [
  "auth.login",
  "auth.password_changed",
  "user.create",
  "user.update",
  "user.reset_password",
  "profile.update",
  "product.create",
  "product.update",
  "variant.create",
  "variant.price_change",
  "stock.adjust",
  "payment_method.create",
  "payment_method.update",
  "payment_method.payout_change",
  "faq.create",
  "delivery_zone.update",
];

function show(value: unknown): string {
  if (value === null || value === undefined) return "empty";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** One short line per changed field: "price: 2500.00 → 2700.00". Never renders HTML. */
export function summariseChange(before: AuditEntry["before"], after: AuditEntry["after"]): string[] {
  const keys = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  const lines: string[] = [];
  for (const key of keys) {
    const b = before?.[key];
    const a = after?.[key];
    if (JSON.stringify(b) === JSON.stringify(a)) continue;
    const text = !before ? `${key}: ${show(a)}` : !after ? `${key}: ${show(b)} removed` : `${key}: ${show(b)} → ${show(a)}`;
    lines.push(text.length > 160 ? `${text.slice(0, 157)}…` : text);
  }
  return lines;
}

export function ActivityPage() {
  const { api, profile } = useAuthed();
  const [filter, setFilter] = useState("");
  const [extra, setExtra] = useState<AuditEntry[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const more = useAction();

  const people = useLoad(() => api.business.users(), [api]);
  const first = useLoad(() => api.business.auditLogs({ limit: 25, action: filter || undefined }), [api, filter]);

  useEffect(() => {
    setExtra([]);
    setCursor(first.data?.next_cursor ?? null);
  }, [first.data]);

  const names = new Map((people.data ?? []).map((u) => [u.id, u.name]));
  const actor = (id: string | null) =>
    id === null ? "JasiriHub (platform)" : id === profile.user.id ? "You" : (names.get(id) ?? "A former team member");

  const loadMore = async () => {
    const page = await more.run(() => api.business.auditLogs({ limit: 25, cursor, action: filter || undefined }));
    if (page) {
      setExtra((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    }
  };

  const entries = [...(first.data?.items ?? []), ...extra];

  return (
    <>
      <PageHeader title="Activity" intro="A record of important changes to your business, newest first." />
      <div className="toolbar">
        <SelectField label="Show" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All activity</option>
          {ACTIONS.map((a) => (
            <option key={a} value={a}>{titleCase(a)}</option>
          ))}
        </SelectField>
      </div>
      <ErrorNotice error={first.error ?? more.error} />
      {first.loading && entries.length === 0 ? <Loading /> : null}
      {!first.loading && !first.error && entries.length === 0 ? <Empty title="Nothing recorded yet" /> : null}
      <ul className="timeline">
        {entries.map((entry) => {
          const lines = summariseChange(entry.before, entry.after);
          return (
            <li key={entry.id} className={entry.action.endsWith("payout_change") ? "timeline-alert" : undefined}>
              <div className="timeline-head">
                <strong>{titleCase(entry.action)}</strong>
                {entry.action.endsWith("payout_change") ? <Badge tone="warn">Payout details</Badge> : null}
                <small>{formatDateTime(entry.created_at)} · {actor(entry.actor_user_id)}</small>
              </div>
              {lines.length > 0 ? (
                <ul className="changes">
                  {lines.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              ) : null}
            </li>
          );
        })}
      </ul>
      <LoadMore next={cursor} busy={more.pending} onClick={() => void loadMore()} />
    </>
  );
}
