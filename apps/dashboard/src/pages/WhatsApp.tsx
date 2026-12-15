import { useState } from "react";
import type { FormEvent } from "react";
import { useAuthed } from "../auth/session";
import { Badge, Button, ConfirmDialog, Dialog, Empty, ErrorNotice, Loading, Notice, PageHeader, TextField } from "../components/ui";
import { fieldError, useAction, useLoad } from "../hooks";

function ConnectDialog({ onClose, onSaved }: { onClose(): void; onSaved(): void }) {
  const { api } = useAuthed();
  const action = useAction();
  const [phoneNumberId, setPhoneNumberId] = useState("");
  const [wabaId, setWabaId] = useState("");
  const [display, setDisplay] = useState("");
  const [token, setToken] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const saved = await action.run(() =>
      api.whatsapp.connect({
        phone_number_id: phoneNumberId.trim(),
        waba_id: wabaId.trim() || null,
        display_number: display.trim() || null,
        access_token: token.trim(),
      }),
    );
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title="Connect your WhatsApp number" onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Phone number ID" value={phoneNumberId} required inputMode="numeric" autoComplete="off"
          hint="From Meta: WhatsApp > API Setup. This is an ID, not the phone number itself."
          onChange={(e) => setPhoneNumberId(e.target.value)} error={fieldError(action.error, "phone_number_id")} />
        <TextField label="WhatsApp Business Account ID (optional)" value={wabaId} inputMode="numeric" autoComplete="off"
          onChange={(e) => setWabaId(e.target.value)} error={fieldError(action.error, "waba_id")} />
        <TextField label="Display number (optional)" value={display} placeholder="+254..." autoComplete="off"
          onChange={(e) => setDisplay(e.target.value)} error={fieldError(action.error, "display_number")} />
        <TextField label="Access token" type="password" value={token} required autoComplete="off"
          hint="A permanent token from a Meta system user. It is stored encrypted and never shown again."
          onChange={(e) => setToken(e.target.value)} error={fieldError(action.error, "access_token")} />
        <div className="row">
          <Button type="submit" busy={action.pending}>Connect number</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function WhatsAppPage() {
  const { api, can } = useAuthed();
  const load = useLoad(() => api.whatsapp.account(), [api]);
  const [connecting, setConnecting] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const remove = useAction();
  const account = load.data;

  const disconnect = async () => {
    const done = await remove.run(async () => {
      await api.whatsapp.disconnect();
      return true;
    });
    if (done) {
      setDisconnecting(false);
      load.reload();
    }
  };

  return (
    <>
      <PageHeader title="WhatsApp number" intro="The business number your customers message. Each business connects its own number."
        actions={can.connectWhatsApp ? <Button onClick={() => setConnecting(true)}>{account?.connected ? "Replace connection" : "Connect number"}</Button> : null} />
      <ErrorNotice error={load.error} />
      {load.loading && !account ? <Loading /> : null}
      {account && !account.connected ? (
        <Empty title="No number connected">
          {can.connectWhatsApp
            ? "Connect your WhatsApp Business number to start receiving customer messages."
            : "Ask the business owner to connect the WhatsApp number."}
        </Empty>
      ) : null}
      {account?.connected ? (
        <dl className="details">
          <div><dt>Status</dt><dd><Badge tone="good">Connected</Badge></dd></div>
          <div><dt>Number</dt><dd>{account.display_number ?? "Not set"}</dd></div>
          <div><dt>Phone number ID</dt><dd>{account.phone_number_id}</dd></div>
          <div><dt>Access token</dt><dd>{account.token_hint ?? "Stored"} (hidden)</dd></div>
        </dl>
      ) : null}
      {account?.send_mode === "dry_run" ? (
        <Notice kind="warning">
          Test mode: the assistant's replies are recorded here but <strong>not sent</strong> to customers. JasiriHub switches
          this to live when you are ready.
        </Notice>
      ) : null}
      {account?.connected && can.connectWhatsApp ? (
        <p><Button variant="danger" onClick={() => setDisconnecting(true)}>Disconnect number</Button></p>
      ) : null}
      {connecting ? <ConnectDialog onClose={() => setConnecting(false)} onSaved={() => load.reload()} /> : null}
      {disconnecting ? (
        <ConfirmDialog title="Disconnect number" confirmLabel="Disconnect" busy={remove.pending} error={remove.error}
          message="Customers will no longer reach the assistant and no replies will be sent. You can connect again later."
          onClose={() => { remove.clearError(); setDisconnecting(false); }} onConfirm={() => void disconnect()} />
      ) : null}
    </>
  );
}
