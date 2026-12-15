import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { BusinessProfile, Language } from "../api/types";
import { Button, ErrorNotice, Loading, Notice, PageHeader, SelectField, TextAreaField, TextField } from "../components/ui";

interface Draft {
  name: string;
  default_language: Language;
  contact_phone: string;
  contact_email: string;
  address: string;
  business_hours: string;
  reservation_window_hours: string;
}

function toDraft(p: BusinessProfile): Draft {
  return {
    name: p.name,
    default_language: p.default_language,
    contact_phone: p.contact_phone ?? "",
    contact_email: p.contact_email ?? "",
    address: p.address ?? "",
    business_hours: p.business_hours ?? "",
    reservation_window_hours: String(p.reservation_window_hours),
  };
}

export function ProfilePage() {
  const { api, can, session } = useAuthed();
  const load = useLoad(() => api.business.profile(), [api]);
  const save = useAction();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (load.data) setDraft(toDraft(load.data));
  }, [load.data]);

  if (load.loading && !draft) return <Loading />;
  if (load.error || !draft) return <ErrorNotice error={load.error ?? new Error("unavailable")} />;

  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => {
    setSaved(false);
    setDraft({ ...draft, [key]: value });
  };
  const readOnly = !can.writeProfile;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const hours = Number.parseInt(draft.reservation_window_hours, 10);
    const result = await save.run(() =>
      api.business.updateProfile({
        name: draft.name.trim(),
        default_language: draft.default_language,
        contact_phone: draft.contact_phone.trim() || null,
        contact_email: draft.contact_email.trim() || null,
        address: draft.address.trim() || null,
        business_hours: draft.business_hours.trim() || null,
        reservation_window_hours: Number.isFinite(hours) ? hours : 24,
      }),
    );
    if (result) {
      setSaved(true);
      load.setData(result);
      void session.refreshProfile();
    }
  };

  return (
    <>
      <PageHeader title="Business profile" intro="How your business appears to customers and in the assistant." />
      {readOnly ? <Notice>Only the business owner can edit these details.</Notice> : null}
      <form className="form form-narrow" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={save.error} />
        {saved ? <Notice kind="success">Profile saved.</Notice> : null}
        <TextField label="Business name" value={draft.name} disabled={readOnly} required
          error={fieldError(save.error, "name")} onChange={(e) => set("name", e.target.value)} />
        <SelectField label="Default customer language" value={draft.default_language} disabled={readOnly}
          onChange={(e) => set("default_language", e.target.value as Language)}>
          <option value="en">English</option>
          <option value="sw">Kiswahili</option>
        </SelectField>
        <TextField label="Contact phone" type="tel" value={draft.contact_phone} disabled={readOnly}
          error={fieldError(save.error, "contact_phone")} onChange={(e) => set("contact_phone", e.target.value)} />
        <TextField label="Contact email" type="email" value={draft.contact_email} disabled={readOnly}
          error={fieldError(save.error, "contact_email")} onChange={(e) => set("contact_email", e.target.value)} />
        <TextField label="Address" value={draft.address} disabled={readOnly}
          onChange={(e) => set("address", e.target.value)} />
        <TextAreaField label="Business hours" value={draft.business_hours} disabled={readOnly}
          hint="For example: Mon–Sat 9:00–18:00, closed Sundays." onChange={(e) => set("business_hours", e.target.value)} />
        <TextField label="Hold unpaid orders for (hours)" type="number" min={1} max={168} value={draft.reservation_window_hours}
          disabled={readOnly} hint="How long stock stays reserved for an order that has not been completed."
          error={fieldError(save.error, "reservation_window_hours")}
          onChange={(e) => set("reservation_window_hours", e.target.value)} />
        <p className="hint">Currency: {load.data?.currency} · Time zone: {load.data?.timezone}</p>
        {readOnly ? null : (
          <Button type="submit" busy={save.pending}>
            Save changes
          </Button>
        )}
      </form>
    </>
  );
}
