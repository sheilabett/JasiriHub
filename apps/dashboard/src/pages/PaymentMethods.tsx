import { useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { PaymentMethod, PaymentType } from "../api/types";
import {
  Badge,
  Button,
  CheckField,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  Notice,
  PageHeader,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";

interface DetailField {
  key: string;
  label: string;
  hint?: string;
  inputMode?: "numeric" | "tel" | "text";
}

export const PAYMENT_TYPES: { type: PaymentType; label: string; fields: DetailField[] }[] = [
  {
    type: "mpesa_paybill",
    label: "M-PESA Paybill",
    fields: [
      { key: "paybill_number", label: "Paybill number", inputMode: "numeric" },
      { key: "account_format", label: "Account number to use", hint: "For example: your order number." },
    ],
  },
  { type: "mpesa_till", label: "M-PESA Till (Buy Goods)", fields: [{ key: "till_number", label: "Till number", inputMode: "numeric" }] },
  {
    type: "mpesa_send_money",
    label: "M-PESA Send Money",
    fields: [
      { key: "phone", label: "Phone number", inputMode: "tel", hint: "Like +254712345678." },
      { key: "registered_name", label: "Name registered on M-PESA" },
    ],
  },
  {
    type: "bank_transfer",
    label: "Bank transfer",
    fields: [
      { key: "bank", label: "Bank" },
      { key: "account_name", label: "Account name" },
      { key: "account_number", label: "Account number" },
    ],
  },
  { type: "cash_on_delivery", label: "Cash on delivery", fields: [] },
  { type: "pay_on_pickup", label: "Pay on pickup", fields: [] },
  { type: "other", label: "Other", fields: [] },
];

const typeDef = (type: PaymentType) => PAYMENT_TYPES.find((t) => t.type === type) ?? PAYMENT_TYPES[0]!;

function summary(method: PaymentMethod): string {
  return typeDef(method.type)
    .fields.map((f) => method.details[f.key])
    .filter(Boolean)
    .join(" · ");
}

function MethodDialog({ method, onClose, onSaved }: { method?: PaymentMethod; onClose(): void; onSaved(): void }) {
  const { api } = useAuthed();
  const action = useAction();
  const [type, setType] = useState<PaymentType>(method?.type ?? "mpesa_till");
  const [label, setLabel] = useState(method?.label ?? "");
  const [details, setDetails] = useState<Record<string, string>>(method?.details ?? {});
  const [en, setEn] = useState(method?.instructions_en ?? "");
  const [sw, setSw] = useState(method?.instructions_sw ?? "");
  const [requiresReference, setRequiresReference] = useState(method?.requires_reference ?? false);
  const [enabled, setEnabled] = useState(method?.enabled ?? true);
  const [sort, setSort] = useState(String(method?.sort_order ?? 0));

  const def = typeDef(type);
  const payoutChanged = method ? def.fields.some((f) => (details[f.key] ?? "") !== (method.details[f.key] ?? "")) : false;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const clean: Record<string, string> = {};
    for (const f of def.fields) clean[f.key] = (details[f.key] ?? "").trim();
    const shared = {
      label: label.trim(),
      details: clean,
      instructions_en: en.trim() || null,
      instructions_sw: sw.trim() || null,
      requires_reference: requiresReference,
      enabled,
      sort_order: Number.parseInt(sort, 10) || 0,
    };
    const saved = await action.run(() =>
      method ? api.business.updatePaymentMethod(method.id, shared) : api.business.createPaymentMethod({ type, ...shared }),
    );
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title={method ? "Edit payment method" : "Add a payment method"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <Notice kind="warning">
          Payment details are what customers are told to pay. Any change to them is recorded in Activity and
          JasiriHub is alerted, so unexpected changes can be investigated.
        </Notice>
        <ErrorNotice error={action.error} />
        <SelectField label="Type" value={type} disabled={Boolean(method)} onChange={(e) => { setType(e.target.value as PaymentType); setDetails({}); }}
          hint={method ? "The type cannot be changed. Add a new method instead." : undefined}>
          {PAYMENT_TYPES.map((t) => (
            <option key={t.type} value={t.type}>{t.label}</option>
          ))}
        </SelectField>
        <TextField label="Name shown to customers" value={label} required maxLength={100} onChange={(e) => setLabel(e.target.value)}
          error={fieldError(action.error, "label")} />
        {def.fields.map((f) => (
          <TextField key={f.key} label={f.label} hint={f.hint} inputMode={f.inputMode} value={details[f.key] ?? ""} required
            onChange={(e) => setDetails({ ...details, [f.key]: e.target.value })} />
        ))}
        {payoutChanged ? <Notice kind="warning">You are changing payout details. Double-check them before saving.</Notice> : null}
        <TextAreaField label="Instructions in English" value={en} maxLength={1000} rows={3}
          hint="What customers see, for example: “Pay to Till 123456, then send us the M-PESA code.”"
          onChange={(e) => setEn(e.target.value)} />
        <TextAreaField label="Maelekezo kwa Kiswahili" value={sw} maxLength={1000} rows={3} onChange={(e) => setSw(e.target.value)} />
        <CheckField label="Ask customers for their payment reference (for example the M-PESA code)"
          checked={requiresReference} onChange={(e) => setRequiresReference(e.target.checked)} />
        <CheckField label="Enabled (offered to customers)" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        <TextField label="Display order" type="number" min={0} max={1000} value={sort} onChange={(e) => setSort(e.target.value)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{method ? "Save changes" : "Add method"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function PaymentMethodsPage() {
  const { api, can } = useAuthed();
  const load = useLoad(() => api.business.paymentMethods(), [api]);
  const toggle = useAction();
  const [editing, setEditing] = useState<PaymentMethod | "new" | null>(null);

  const setEnabled = async (method: PaymentMethod) => {
    const saved = await toggle.run(() => api.business.updatePaymentMethod(method.id, { enabled: !method.enabled }));
    if (saved) load.reload();
  };

  return (
    <>
      <PageHeader
        title="Payment methods"
        intro="How customers can pay you. The assistant only ever shares the details saved here."
        actions={can.writeOrderSetup ? <Button onClick={() => setEditing("new")}>Add payment method</Button> : null}
      />
      {!can.writeOrderSetup ? <Notice>Only the business owner can change payment methods.</Notice> : null}
      <ErrorNotice error={load.error ?? toggle.error} />
      {load.loading && !load.data ? <Loading /> : null}
      {load.data && load.data.length === 0 ? (
        <Empty title="No payment methods yet">Add at least one so orders can tell customers how to pay.</Empty>
      ) : null}
      {load.data && load.data.length > 0 ? (
        <ul className="list">
          {load.data.map((m) => (
            <li key={m.id} className="list-item list-item-top">
              <div>
                <strong>{m.label}</strong>
                <small className="block">{typeDef(m.type).label}{summary(m) ? ` · ${summary(m)}` : ""}</small>
                {m.instructions_en ? <p className="pre">{m.instructions_en}</p> : null}
              </div>
              <div className="item-side">
                {m.enabled ? <Badge tone="good">Enabled</Badge> : <Badge tone="off">Disabled</Badge>}
                {can.writeOrderSetup ? (
                  <div className="row">
                    <Button variant="secondary" onClick={() => setEditing(m)}>Edit</Button>
                    <Button variant="secondary" busy={toggle.pending} onClick={() => void setEnabled(m)}>
                      {m.enabled ? "Disable" : "Enable"}
                    </Button>
                  </div>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {editing ? (
        <MethodDialog method={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => load.reload()} />
      ) : null}
    </>
  );
}
