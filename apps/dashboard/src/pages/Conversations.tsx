import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError } from "../api/errors";
import type { Conversation, ConversationMessage, ConversationStatus } from "../api/types";
import { useAuthed } from "../auth/session";
import { Badge, Button, Empty, ErrorNotice, LoadMore, Loading, Notice, PageHeader, SelectField, TextAreaField } from "../components/ui";
import { formatDateTime } from "../format";
import { fieldError, useAction, useLoad } from "../hooks";
import { href } from "../router";

const POLL_MS = 10_000;
const WINDOW_MS = 24 * 60 * 60 * 1000;

const STATUS: Record<ConversationStatus, { label: string; tone: "good" | "warn" | "off" }> = {
  bot: { label: "Assistant replying", tone: "good" },
  handover: { label: "With your team", tone: "warn" },
  closed: { label: "Closed", tone: "off" },
};

/** Refresh quietly while the tab is visible (live push is a later optimisation). */
function usePolling(reload: () => void) {
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") reload();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [reload]);
}

export function ConversationsPage() {
  const { api } = useAuthed();
  const [status, setStatus] = useState<ConversationStatus | "">("");
  const first = useLoad(() => api.whatsapp.conversations({ status: status || undefined, limit: 25 }), [api, status]);
  const more = useAction();
  const [extra, setExtra] = useState<Conversation[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  usePolling(first.reload);

  useEffect(() => {
    setExtra([]);
    setCursor(first.data?.next_cursor ?? null);
  }, [first.data]);

  const items = [...(first.data?.items ?? []), ...extra];
  const loadMore = async () => {
    const page = await more.run(() => api.whatsapp.conversations({ status: status || undefined, limit: 25, cursor }));
    if (page) {
      setExtra((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    }
  };

  return (
    <>
      <PageHeader title="Conversations" intro="Customer chats from WhatsApp. The assistant answers from your own catalogue and FAQs; take over any chat at any time." />
      <div className="toolbar">
        <SelectField label="Show" value={status} onChange={(e) => setStatus(e.target.value as ConversationStatus | "")}>
          <option value="">All conversations</option>
          <option value="handover">With your team</option>
          <option value="bot">Assistant replying</option>
        </SelectField>
      </div>
      <ErrorNotice error={first.error ?? more.error} />
      {first.loading && !first.data ? <Loading /> : null}
      {first.data && items.length === 0 ? (
        <Empty title="No conversations yet">Messages sent to your connected WhatsApp number appear here.</Empty>
      ) : null}
      {items.length > 0 ? (
        <ul className="list">
          {items.map((c) => (
            <li key={c.id} className="list-item">
              <div>
                <a className="item-title" href={href(`conversations/${c.id}`)}>{c.customer.name ?? c.customer.phone}</a>
                <small className="block">{c.customer.name ? `${c.customer.phone} · ` : ""}{formatDateTime(c.last_message_at)}</small>
                {c.preview ? <small className="block pre">{c.preview}</small> : null}
              </div>
              <Badge tone={STATUS[c.status].tone}>{STATUS[c.status].label}</Badge>
            </li>
          ))}
        </ul>
      ) : null}
      <LoadMore next={cursor} busy={more.pending} onClick={() => void loadMore()} />
    </>
  );
}

function windowOpen(c: Conversation | null): boolean {
  if (!c?.last_customer_message_at) return false;
  return Date.now() - new Date(c.last_customer_message_at).getTime() < WINDOW_MS;
}

const SENDER: Record<ConversationMessage["sender"], string> = { customer: "Customer", bot: "Assistant", staff: "Your team" };

export function ConversationPage({ id }: { id: string }) {
  const { api, can } = useAuthed();
  const conversation = useLoad(() => api.whatsapp.conversation(id), [api, id]);
  const messages = useLoad(() => api.whatsapp.messages(id, { limit: 50 }), [api, id]);
  const [older, setOlder] = useState<ConversationMessage[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const more = useAction();
  const toggle = useAction();
  const send = useAction();
  const [body, setBody] = useState("");

  const reloadAll = () => {
    conversation.reload();
    messages.reload();
  };
  usePolling(reloadAll);
  useEffect(() => {
    setOlder([]);
    setCursor(messages.data?.next_cursor ?? null);
  }, [messages.data]);

  const c = conversation.data;
  // The API returns newest first; show the oldest at the top like a chat.
  const thread = [...(messages.data?.items ?? []), ...older].reverse();

  const loadOlder = async () => {
    const page = await more.run(() => api.whatsapp.messages(id, { limit: 50, cursor }));
    if (page) {
      setOlder((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    }
  };
  const handover = async (take: boolean) => {
    const updated = await toggle.run(() => (take ? api.whatsapp.takeOver(id) : api.whatsapp.release(id)));
    if (updated) conversation.setData(updated);
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const text = body.trim();
    if (!text) return;
    const sent = await send.run(() => api.whatsapp.reply(id, text));
    if (sent) {
      setBody("");
      reloadAll();
    }
  };

  const open = windowOpen(c);
  const apiCode = send.error instanceof ApiError ? send.error.code : undefined;

  return (
    <>
      <p className="back"><a href={href("conversations")}>← All conversations</a></p>
      <PageHeader
        title={c ? (c.customer.name ?? c.customer.phone) : "Conversation"}
        intro={c ? `${c.customer.phone}${c.customer.language ? ` · ${c.customer.language === "sw" ? "Kiswahili" : "English"}` : ""}` : undefined}
        actions={
          c && can.handleConversations ? (
            c.status === "handover" ? (
              <Button variant="secondary" busy={toggle.pending} onClick={() => void handover(false)}>Hand back to assistant</Button>
            ) : (
              <Button busy={toggle.pending} onClick={() => void handover(true)}>Take over this chat</Button>
            )
          ) : null
        }
      />
      <ErrorNotice error={conversation.error ?? messages.error ?? toggle.error} />
      {c ? (
        <p>
          <Badge tone={STATUS[c.status].tone}>{STATUS[c.status].label}</Badge>
          {c.customer.opted_out ? <> <Badge tone="warn">Opted out of messages</Badge></> : null}
        </p>
      ) : null}
      {messages.loading && !messages.data ? <Loading /> : null}
      <LoadMore next={cursor} busy={more.pending} onClick={() => void loadOlder()} />
      <ol className="thread" aria-label="Messages">
        {thread.map((m) => (
          <li key={m.id} className={`bubble bubble-${m.direction}`}>
            <small className="bubble-meta">
              {SENDER[m.sender]} · {formatDateTime(m.created_at)}
              {m.direction === "out" ? ` · ${m.status}${m.error_code ? ` (${m.error_code})` : ""}` : ""}
            </small>
            <p className="pre">{m.body ?? `(${m.type} message: open WhatsApp to view)`}</p>
          </li>
        ))}
      </ol>
      {can.handleConversations && c ? (
        <form className="form reply" onSubmit={(e) => void submit(e)} noValidate>
          {!open ? (
            <Notice kind="warning">
              The 24-hour reply window has closed. You can reply again once the customer messages you.
            </Notice>
          ) : null}
          {apiCode === "customer_opted_out" || apiCode === "no_whatsapp_account" || apiCode === "outside_service_window" ? (
            <ErrorNotice error={send.error} />
          ) : null}
          <TextAreaField label="Reply as your team" value={body} maxLength={1000} rows={3}
            hint="Sending a reply also takes the chat over, so the assistant stays quiet until you hand it back."
            onChange={(e) => setBody(e.target.value)} error={fieldError(send.error, "body")} />
          <div className="row">
            <Button type="submit" busy={send.pending} disabled={!open || !body.trim()}>Send reply</Button>
          </div>
        </form>
      ) : null}
    </>
  );
}
