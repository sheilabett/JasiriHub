import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import {
  Badge,
  Button,
  CheckField,
  ConfirmDialog,
  Dialog,
  ErrorNotice,
  Loading,
  Notice,
  PageHeader,
  TempPasswordPanel,
  InvitePanel,
  type InviteInfo,
  TextField,
} from "../components/ui";
import { ROLE_LABEL, formatDateTime } from "../format";
import { href } from "../router";
import type { TenantDetail, TenantUserRow } from "./api";
import { usePlatform } from "./context";
import { PLAN_LABEL, StatusBadge } from "./Businesses";

interface Temp {
  email: string;
  password: string;
}

function TextDialog({
  title,
  label,
  confirmLabel,
  danger,
  busy,
  error,
  onClose,
  onConfirm,
}: {
  title: string;
  label: string;
  confirmLabel: string;
  danger?: boolean;
  busy: boolean;
  error: unknown;
  onClose(): void;
  onConfirm(text: string): void;
}) {
  const [text, setText] = useState("");
  return (
    <Dialog title={title} onClose={onClose}>
      <form
        className="form"
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm(text.trim());
        }}
      >
        <ErrorNotice error={error as never} />
        <TextField label={label} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="row">
          <Button type="submit" variant={danger ? "danger" : "primary"} busy={busy}>
            {confirmLabel}
          </Button>
          <Button variant="link" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

type Pending =
  | { kind: "suspend" }
  | { kind: "approve" }
  | { kind: "reject" }
  | { kind: "confirm-payment" }
  | { kind: "remove-services" }
  | { kind: "reset-password"; user: TenantUserRow }
  | { kind: "reset-mfa"; user: TenantUserRow }
  | { kind: "disable"; user: TenantUserRow }
  | null;

function AddOwnerDialog({
  tenantId,
  onClose,
  onCreated,
}: {
  tenantId: string;
  onClose(): void;
  onCreated(invite: InviteInfo): void;
}) {
  const { api } = usePlatform();
  const action = useAction();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const created = await action.run(() =>
      api.addOwner(tenantId, {
        email: email.trim(),
        name: name.trim(),
        ...(phone.trim() ? { phone: phone.trim() } : {}),
      }),
    );
    if (created) {
      onCreated({
        name: created.user.name,
        email: created.user.email,
        phone: created.user.phone,
        url: created.invite.url,
        message: created.invite.message,
        emailStatus: created.invite.email_status,
        expiresAt: created.invite.expires_at,
      });
      onClose();
    }
  };

  return (
    <Dialog title="Add another owner" onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Full name" value={name} onChange={(e) => setName(e.target.value)} required
          error={fieldError(action.error, "name")} />
        <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required
          error={fieldError(action.error, "email")} />
        <TextField label="Mobile number" type="tel" value={phone} placeholder="+254712345678"
          hint="With the country code." onChange={(e) => setPhone(e.target.value)}
          error={fieldError(action.error, "phone")} />
        <p className="hint">They get a one-time link to choose their own password.</p>
        <div className="row">
          <Button type="submit" busy={action.pending}>
            Add owner
          </Button>
          <Button variant="link" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function BusinessDetailPage({ id }: { id: string }) {
  const { api } = usePlatform();
  const load = useLoad(() => api.tenant(id), [api, id]);
  const catalogue = useLoad(() => api.services(), [api]);
  const action = useAction();
  const [selected, setSelected] = useState<string[] | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const [temp, setTemp] = useState<Temp | null>(null);
  const [invite, setInvite] = useState<InviteInfo | null>(null);
  const [addingOwner, setAddingOwner] = useState(false);
  const [saved, setSaved] = useState(false);

  const tenant = load.data;
  useEffect(() => {
    if (tenant) setSelected(tenant.services);
  }, [tenant]);

  const apply = (next: TenantDetail) => load.setData(next);

  const removing = tenant && selected ? tenant.services.filter((k) => !selected.includes(k)) : [];
  const changed =
    tenant && selected
      ? selected.length !== tenant.services.length || selected.some((k) => !tenant.services.includes(k))
      : false;

  const saveServices = async () => {
    if (!tenant || !selected) return;
    const next = await action.run(() => api.setServices(tenant.id, selected));
    if (next) {
      apply(next);
      setPending(null);
      setSaved(true);
    }
  };
  const setStatus = async (status: "active" | "suspended") => {
    if (!tenant) return;
    const next = await action.run(() => api.setStatus(tenant.id, status));
    if (next) {
      apply(next);
      setPending(null);
    }
  };
  const approve = async () => {
    if (!tenant) return;
    const next = await action.run(() => api.approve(tenant.id));
    if (next) {
      apply(next);
      setPending(null);
      load.reload();
    }
  };
  const reject = async (reason: string) => {
    if (!tenant) return;
    const next = await action.run(() => api.reject(tenant.id, reason));
    if (next) {
      apply(next);
      setPending(null);
    }
  };
  const confirmPayment = async (reference: string) => {
    if (!tenant) return;
    const next = await action.run(() => api.confirmPayment(tenant.id, reference));
    if (next) {
      apply(next);
      setPending(null);
    }
  };
  const resetPassword = async (user: TenantUserRow) => {
    if (!tenant) return;
    const result = await action.run(() => api.resetPassword(tenant.id, user.id));
    if (result) {
      setTemp({ email: user.email, password: result.temporary_password });
      setPending(null);
      load.reload();
    }
  };
  const resendInvite = async (user: TenantUserRow) => {
    if (!tenant) return;
    const result = await action.run(() => api.resendInvite(tenant.id, user.id));
    if (result) {
      setInvite({
        name: user.name,
        email: user.email,
        phone: user.phone,
        url: result.invite.url,
        message: result.invite.message,
        emailStatus: result.invite.email_status,
        expiresAt: result.invite.expires_at,
      });
      load.reload();
    }
  };
  const resetMfa = async (user: TenantUserRow) => {
    if (!tenant) return;
    const result = await action.run(() => api.resetMfa(tenant.id, user.id));
    if (result) {
      setPending(null);
      load.reload();
    }
  };
  const setUserStatus = async (user: TenantUserRow, status: "active" | "disabled") => {
    if (!tenant) return;
    const result = await action.run(() => api.setUserStatus(tenant.id, user.id, status));
    if (result) {
      setPending(null);
      load.reload();
    }
  };

  if (load.loading && !tenant) return <Loading />;
  if (!tenant) {
    return (
      <>
        <ErrorNotice error={load.error} />
        <p>
          <a href={href("platform/businesses")}>Back to businesses</a>
        </p>
      </>
    );
  }

  const suspended = tenant.status === "suspended";
  const awaiting = tenant.status === "pending";
  const rejected = tenant.status === "rejected";
  const confirmError = pending ? action.error : null;

  return (
    <>
      <p>
        <a href={href("platform/businesses")}>← All businesses</a>
      </p>
      <PageHeader
        title={tenant.name}
        intro={`Slug: ${tenant.slug} · created ${formatDateTime(tenant.created_at)}`}
        actions={
          awaiting ? (
            <>
              <Button onClick={() => setPending({ kind: "approve" })}>Approve business</Button>
              <Button variant="danger" onClick={() => setPending({ kind: "reject" })}>
                Reject
              </Button>
            </>
          ) : rejected ? null : suspended ? (
            <Button busy={action.pending && !pending} onClick={() => void setStatus("active")}>
              Reactivate business
            </Button>
          ) : (
            <Button variant="danger" onClick={() => setPending({ kind: "suspend" })}>
              Suspend business
            </Button>
          )
        }
      />
      {awaiting ? (
        <Notice kind="warning">
          This business signed up itself and is waiting for you. The owner can sign in but cannot use anything, and no
          services are on until you approve it.
        </Notice>
      ) : null}
      {rejected ? (
        <Notice kind="warning">
          Rejected{tenant.rejected_reason ? `: ${tenant.rejected_reason}` : "."} Nobody in this business can sign in.
        </Notice>
      ) : null}
      {tenant.restriction === "trial_expired" ? (
        <Notice kind="warning">
          The free trial has ended. The owner can sign in but cannot use anything until you confirm their payment.
        </Notice>
      ) : null}
      {suspended ? (
        <Notice kind="warning">This business is suspended. Nobody in it can sign in until you reactivate it.</Notice>
      ) : null}
      {temp ? <TempPasswordPanel email={temp.email} password={temp.password} onDismiss={() => setTemp(null)} /> : null}
      {invite ? <InvitePanel invite={invite} onDismiss={() => setInvite(null)} /> : null}
      <ErrorNotice error={pending || addingOwner ? null : action.error} />

      <section className="panel" aria-labelledby="profile-title">
        <h2 id="profile-title">Profile</h2>
        <dl className="facts">
          <div>
            <dt>Status</dt>
            <dd>
              <StatusBadge status={tenant.status} restriction={tenant.restriction} />
            </dd>
          </div>
          <div>
            <dt>Currency</dt>
            <dd>{tenant.currency}</dd>
          </div>
          <div>
            <dt>Default language</dt>
            <dd>{tenant.default_language === "sw" ? "Kiswahili" : "English"}</dd>
          </div>
          <div>
            <dt>Contact phone</dt>
            <dd>{tenant.contact_phone ?? "Not set"}</dd>
          </div>
          <div>
            <dt>Contact email</dt>
            <dd>{tenant.contact_email ?? "Not set"}</dd>
          </div>
        </dl>
      </section>

      {tenant.plan ? (
        <section className="panel" aria-labelledby="plan-title">
          <h2 id="plan-title">Subscription</h2>
          <dl className="facts">
            <div>
              <dt>Plan</dt>
              <dd>{PLAN_LABEL[tenant.plan]}</dd>
            </div>
            <div>
              <dt>Chose</dt>
              <dd>{tenant.billing_mode === "paid" ? "Pay now" : "Free trial"}</dd>
            </div>
            <div>
              <dt>Payment reference</dt>
              <dd>{tenant.payment_reference ?? "None given"}</dd>
            </div>
            <div>
              <dt>Payment confirmed</dt>
              <dd>{tenant.payment_confirmed_at ? formatDateTime(tenant.payment_confirmed_at) : "No"}</dd>
            </div>
            <div>
              <dt>Approved</dt>
              <dd>{tenant.approved_at ? formatDateTime(tenant.approved_at) : "Not yet"}</dd>
            </div>
            {tenant.trial_ends_at ? (
              <div>
                <dt>Trial ends</dt>
                <dd>{formatDateTime(tenant.trial_ends_at)}</dd>
              </div>
            ) : null}
          </dl>
          {tenant.status === "active" && !tenant.payment_confirmed_at ? (
            <Button variant="secondary" onClick={() => setPending({ kind: "confirm-payment" })}>
              Confirm payment received
            </Button>
          ) : null}
        </section>
      ) : null}

      <section className="panel" aria-labelledby="services-title">
        <h2 id="services-title">Services</h2>
        <p className="hint">A business sees and can use only the services ticked here.</p>
        <ErrorNotice error={catalogue.error} />
        {saved && !changed ? <Notice kind="success">Services saved.</Notice> : null}
        <fieldset className="fieldset">
          <legend className="sr-only">Services enabled for {tenant.name}</legend>
          {catalogue.data?.map((service) => {
            const on = selected?.includes(service.key) ?? false;
            // A planned service already granted stays ticked but cannot be changed here.
            const locked = !service.available;
            return (
              <CheckField
                key={service.key}
                label={service.available ? service.label : `${service.label} (planned)`}
                hint={service.description}
                checked={on}
                disabled={locked}
                onChange={(e) => {
                  setSaved(false);
                  setSelected((current) =>
                    e.target.checked
                      ? [...new Set([...(current ?? []), service.key])]
                      : (current ?? []).filter((k) => k !== service.key),
                  );
                }}
              />
            );
          })}
        </fieldset>
        <Button
          disabled={!changed}
          busy={action.pending && !pending && changed}
          onClick={() => (removing.length > 0 ? setPending({ kind: "remove-services" }) : void saveServices())}
        >
          Save services
        </Button>
      </section>

      <section aria-labelledby="users-title">
        <div className="page-header">
          <h2 id="users-title">People</h2>
          <div className="page-actions">
            <Button variant="secondary" onClick={() => setAddingOwner(true)}>
              Add another owner
            </Button>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <caption className="sr-only">People in {tenant.name}</caption>
            <thead>
              <tr>
                <th scope="col">Person</th>
                <th scope="col">Role</th>
                <th scope="col">Status</th>
                <th scope="col">Two-step</th>
                <th scope="col">Must change password</th>
                <th scope="col">Last sign-in</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {tenant.users.map((user) => (
                <tr key={user.id}>
                  <th scope="row">
                    {user.name}
                    <small className="block">{user.email}</small>
                    {user.phone ? <small className="block">{user.phone}</small> : null}
                  </th>
                  <td>{ROLE_LABEL[user.role]}</td>
                  <td>
                    <Badge tone={user.status === "active" ? "good" : "off"}>
                      {user.status === "active" ? "Active" : "Disabled"}
                    </Badge>
                  </td>
                  <td>{user.mfa_enabled ? "On" : "Off"}</td>
                  <td>{user.invite_pending ? "Invited, not yet joined" : user.must_change_password ? "Yes" : "No"}</td>
                  <td>{formatDateTime(user.last_login_at)}</td>
                  <td className="actions">
                    {user.invite_pending || !user.last_login_at ? (
                      <Button variant="secondary" onClick={() => void resendInvite(user)}>
                        New invite link
                      </Button>
                    ) : null}
                    <Button variant="secondary" onClick={() => setPending({ kind: "reset-password", user })}>
                      Reset password
                    </Button>
                    <Button
                      variant="secondary"
                      disabled={!user.mfa_enabled}
                      onClick={() => setPending({ kind: "reset-mfa", user })}
                    >
                      Reset two-step
                    </Button>
                    {user.status === "active" ? (
                      <Button variant="secondary" onClick={() => setPending({ kind: "disable", user })}>
                        Disable
                      </Button>
                    ) : (
                      <Button variant="secondary" onClick={() => void setUserStatus(user, "active")}>
                        Enable
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {addingOwner ? (
        <AddOwnerDialog tenantId={tenant.id} onClose={() => setAddingOwner(false)} onCreated={(i) => { setInvite(i); load.reload(); }} />
      ) : null}

      {pending?.kind === "approve" && tenant.plan ? (
        <ConfirmDialog
          title="Approve this business?"
          message={`The ${PLAN_LABEL[tenant.plan]} plan's services switch on now. ${
            tenant.billing_mode === "paid"
              ? `Check that payment reference "${tenant.payment_reference ?? "(none)"}" really arrived: approving marks it as paid.`
              : "Their free trial starts now and lasts one day."
          }`}
          confirmLabel="Approve and switch on services"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void approve()}
        />
      ) : null}
      {pending?.kind === "reject" ? (
        <TextDialog
          title="Reject this business"
          label="Reason (optional, shown to the owner)"
          confirmLabel="Reject business"
          danger
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={(reason) => void reject(reason)}
        />
      ) : null}
      {pending?.kind === "confirm-payment" ? (
        <TextDialog
          title="Confirm payment received"
          label="Payment reference (optional)"
          confirmLabel="Mark as paid"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={(reference) => void confirmPayment(reference)}
        />
      ) : null}
      {pending?.kind === "suspend" ? (
        <ConfirmDialog
          title="Suspend this business?"
          message="Suspended businesses cannot sign in, and their WhatsApp assistant stops replying. You can reactivate it at any time."
          confirmLabel="Suspend business"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void setStatus("suspended")}
        />
      ) : null}
      {pending?.kind === "remove-services" ? (
        <ConfirmDialog
          title="Remove services?"
          message="Removing a service hides it from this business immediately."
          confirmLabel="Save services"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void saveServices()}
        />
      ) : null}
      {pending?.kind === "reset-password" ? (
        <ConfirmDialog
          title="Reset password?"
          message={`${pending.user.email} will be signed out everywhere and given a new temporary password.`}
          confirmLabel="Reset password"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void resetPassword(pending.user)}
        />
      ) : null}
      {pending?.kind === "reset-mfa" ? (
        <ConfirmDialog
          title="Reset two-step verification?"
          message={`Only do this after confirming it is really ${pending.user.email}. They can sign in with just their password until they set two-step verification up again.`}
          confirmLabel="Reset two-step verification"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void resetMfa(pending.user)}
        />
      ) : null}
      {pending?.kind === "disable" ? (
        <ConfirmDialog
          title="Disable this person?"
          message={`${pending.user.email} will be signed out and cannot sign in until you enable them again.`}
          confirmLabel="Disable"
          busy={action.pending}
          error={confirmError}
          onClose={() => setPending(null)}
          onConfirm={() => void setUserStatus(pending.user, "disabled")}
        />
      ) : null}
    </>
  );
}
