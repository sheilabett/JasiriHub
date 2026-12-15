import { useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import {
  Badge,
  Button,
  CheckField,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  InvitePanel,
  type InviteInfo,
  TextField,
} from "../components/ui";
import { formatDateTime } from "../format";
import { href } from "../router";
import { usePlatform } from "./context";

export const SLUG_RE = /^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$/;
const PILOT = ["catalogue", "whatsapp_ai", "orders"];

export const PLAN_LABEL = { standard: "Standard", premium: "Premium" } as const;

export function StatusBadge({ status, restriction }: { status: string; restriction: string | null }) {
  if (status === "pending") return <Badge tone="warn">Awaiting approval</Badge>;
  if (status === "rejected") return <Badge tone="off">Rejected</Badge>;
  if (status === "suspended") return <Badge tone="warn">Suspended</Badge>;
  if (restriction === "trial_expired") return <Badge tone="warn">Trial ended</Badge>;
  return <Badge tone="good">Active</Badge>;
}

export function slugify(name: string): string {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60)
    .replace(/-+$/g, "");
}

interface Created {
  invite: InviteInfo;
  businessId: string;
  businessName: string;
}

function NewBusinessDialog({ onClose, onCreated }: { onClose(): void; onCreated(created: Created): void }) {
  const { api } = usePlatform();
  const catalogue = useLoad(() => api.services(), [api]);
  const action = useAction();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [selected, setSelected] = useState<string[]>(PILOT);
  const [ownerName, setOwnerName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerPhone, setOwnerPhone] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [slugProblem, setSlugProblem] = useState<string | undefined>();

  const toggle = (key: string, on: boolean) =>
    setSelected((current) => (on ? [...new Set([...current, key])] : current.filter((k) => k !== key)));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!SLUG_RE.test(slug)) {
      setSlugProblem("Use 3-60 characters: lowercase letters, digits and hyphens, starting and ending with a letter or digit.");
      return;
    }
    setSlugProblem(undefined);
    const created = await action.run(() =>
      api.createTenant({
        name: name.trim(),
        slug,
        services: selected,
        owner_email: ownerEmail.trim(),
        owner_name: ownerName.trim(),
        ...(ownerPhone.trim() ? { owner_phone: ownerPhone.trim() } : {}),
        ...(contactPhone.trim() ? { contact_phone: contactPhone.trim() } : {}),
        ...(contactEmail.trim() ? { contact_email: contactEmail.trim() } : {}),
      }),
    );
    if (created) {
      onCreated({
        invite: {
          name: created.owner.name,
          email: created.owner.email,
          phone: created.owner.phone,
          url: created.invite.url,
          message: created.invite.message,
          emailStatus: created.invite.email_status,
          expiresAt: created.invite.expires_at,
        },
        businessId: created.tenant.id,
        businessName: created.tenant.name,
      });
      onClose();
    }
  };

  return (
    <Dialog title="New business" onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField
          label="Business name"
          value={name}
          required
          error={fieldError(action.error, "name")}
          onChange={(e) => {
            setName(e.target.value);
            if (!slugTouched) setSlug(slugify(e.target.value));
          }}
        />
        <TextField
          label="Short name for the web address (slug)"
          value={slug}
          required
          hint="Lowercase letters, digits and hyphens. Cannot be changed later."
          error={slugProblem ?? fieldError(action.error, "slug")}
          onChange={(e) => {
            setSlugTouched(true);
            setSlug(e.target.value.toLowerCase());
          }}
        />
        <fieldset className="fieldset">
          <legend>Services this business can use</legend>
          {catalogue.loading && !catalogue.data ? <Loading /> : null}
          <ErrorNotice error={catalogue.error} />
          {catalogue.data?.map((service) => (
            <CheckField
              key={service.key}
              label={service.available ? service.label : `${service.label} (planned)`}
              hint={service.description}
              checked={selected.includes(service.key)}
              disabled={!service.available}
              onChange={(e) => toggle(service.key, e.target.checked)}
            />
          ))}
        </fieldset>
        <TextField label="Owner's full name" value={ownerName} required onChange={(e) => setOwnerName(e.target.value)}
          error={fieldError(action.error, "owner_name")} />
        <TextField label="Owner's email" type="email" value={ownerEmail} required
          onChange={(e) => setOwnerEmail(e.target.value)} error={fieldError(action.error, "owner_email")} />
        <TextField label="Owner's mobile number" type="tel" value={ownerPhone} placeholder="+254712345678"
          hint="With the country code. Used to share the sign-up link on WhatsApp and to reach them."
          onChange={(e) => setOwnerPhone(e.target.value)} error={fieldError(action.error, "owner_phone")} />
        <TextField label="Business phone (optional)" type="tel" value={contactPhone} placeholder="+254722111222"
          onChange={(e) => setContactPhone(e.target.value)} error={fieldError(action.error, "contact_phone")} />
        <TextField label="Business email (optional)" type="email" value={contactEmail}
          onChange={(e) => setContactEmail(e.target.value)} error={fieldError(action.error, "contact_email")} />
        <p className="hint">
          The owner gets a one-time link to choose their own password. It is emailed when email is set up, and you
          can always share it on WhatsApp.
        </p>
        <div className="row">
          <Button type="submit" busy={action.pending}>
            Create business
          </Button>
          <Button variant="link" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function BusinessesPage() {
  const { api } = usePlatform();
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [onlyPending, setOnlyPending] = useState(false);
  const load = useLoad(() => api.tenants(query, onlyPending ? "pending" : undefined), [api, query, onlyPending]);
  const [creating, setCreating] = useState(false);
  const [temp, setTemp] = useState<Created | null>(null);

  return (
    <>
      <PageHeader
        title="Businesses"
        intro="Every business on JasiriHub, including those that signed up and are waiting for approval."
        actions={<Button onClick={() => setCreating(true)}>New business</Button>}
      />
      {temp ? (
        <>
          <p>
            Business <a href={href(`platform/businesses/${temp.businessId}`)}>{temp.businessName}</a> was created.
          </p>
          <InvitePanel invite={temp.invite} onDismiss={() => setTemp(null)} />
        </>
      ) : null}
      <form
        className="toolbar"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          setQuery(input.trim());
        }}
      >
        <TextField label="Search businesses" type="search" value={input} onChange={(e) => setInput(e.target.value)}
          hint="Name or slug" />
        <Button type="submit" variant="secondary">
          Search
        </Button>
        <CheckField
          label="Only businesses waiting for approval"
          checked={onlyPending}
          onChange={(e) => setOnlyPending(e.target.checked)}
        />
      </form>
      {load.loading && !load.data ? <Loading /> : null}
      <ErrorNotice error={load.error} />
      {load.data && load.data.items.length === 0 ? (
        <Empty title={query ? "No businesses match that search" : "No businesses yet"}>
          {query ? "Try a different name or slug." : "Create the first one with New business."}
        </Empty>
      ) : null}
      {load.data && load.data.items.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Businesses</caption>
            <thead>
              <tr>
                <th scope="col">Business</th>
                <th scope="col">Slug</th>
                <th scope="col">Status</th>
                <th scope="col">Services</th>
                <th scope="col">Owners / users</th>
                <th scope="col">Created</th>
              </tr>
            </thead>
            <tbody>
              {load.data.items.map((t) => (
                <tr key={t.id}>
                  <th scope="row">
                    <a href={href(`platform/businesses/${t.id}`)}>{t.name}</a>
                  </th>
                  <td>{t.slug}</td>
                  <td>
                    <StatusBadge status={t.status} restriction={t.restriction} />
                    {t.plan ? <small className="block">{PLAN_LABEL[t.plan]}</small> : null}
                  </td>
                  <td>{t.services.length}</td>
                  <td>
                    {t.owner_count} / {t.user_count}
                  </td>
                  <td>{formatDateTime(t.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {creating ? (
        <NewBusinessDialog
          onClose={() => setCreating(false)}
          onCreated={(created) => {
            setTemp(created);
            load.reload();
          }}
        />
      ) : null}
    </>
  );
}
