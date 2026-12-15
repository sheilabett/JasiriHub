import { useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { Role, TeamUser } from "../api/types";
import {
  Badge,
  Button,
  ConfirmDialog,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  SelectField,
  TempPasswordPanel,
  TextField,
} from "../components/ui";
import { ROLE_LABEL, formatDateTime } from "../format";

type Assignable = Exclude<Role, "owner">;
interface Temp {
  email: string;
  password: string;
}

function CreateUserDialog({ onClose, onCreated }: { onClose(): void; onCreated(temp: Temp): void }) {
  const { api } = useAuthed();
  const action = useAction();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<Assignable>("staff");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const created = await action.run(() => api.business.createUser({ email: email.trim(), name: name.trim(), role }));
    if (created) {
      onCreated({ email: created.email, password: created.temporary_password });
      onClose();
    }
  };

  return (
    <Dialog title="Add a team member" onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Full name" value={name} onChange={(e) => setName(e.target.value)} required
          error={fieldError(action.error, "name")} />
        <TextField label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required
          error={fieldError(action.error, "email")} />
        <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Assignable)}
          hint="Staff can manage the catalogue and FAQs. Read only can view everything but change nothing.">
          <option value="staff">Staff</option>
          <option value="read_only">Read only</option>
        </SelectField>
        <p className="hint">They get a one-time temporary password and must choose their own at first sign-in.</p>
        <div className="row">
          <Button type="submit" busy={action.pending}>Create account</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

type Pending = { kind: "reset-password" | "reset-mfa" | "disable"; user: TeamUser } | null;

export function TeamPage() {
  const { api, profile } = useAuthed();
  const load = useLoad(() => api.business.users(), [api]);
  const action = useAction();
  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState<Pending>(null);
  const [temp, setTemp] = useState<Temp | null>(null);

  const refresh = () => load.reload();

  const changeRole = async (user: TeamUser, role: Assignable) => {
    const updated = await action.run(() => api.business.updateUser(user.id, { role }));
    if (updated) refresh();
  };
  const toggleStatus = async (user: TeamUser) => {
    const updated = await action.run(() =>
      api.business.updateUser(user.id, { status: user.status === "active" ? "disabled" : "active" }),
    );
    if (updated) {
      setPending(null);
      refresh();
    }
  };
  const resetPassword = async (user: TeamUser) => {
    const result = await action.run(() => api.business.resetPassword(user.id));
    if (result) {
      setTemp({ email: result.email, password: result.temporary_password });
      setPending(null);
      refresh();
    }
  };
  const resetMfa = async (user: TeamUser) => {
    const result = await action.run(() => api.business.resetMfa(user.id));
    if (result) {
      setPending(null);
      refresh();
    }
  };

  return (
    <>
      <PageHeader
        title="Team"
        intro="Add people to your business and choose what each of them can do."
        actions={<Button onClick={() => setCreating(true)}>Add team member</Button>}
      />
      {temp ? <TempPasswordPanel email={temp.email} password={temp.password} onDismiss={() => setTemp(null)} /> : null}
      <ErrorNotice error={pending ? null : action.error} />
      {load.loading && !load.data ? <Loading /> : null}
      <ErrorNotice error={load.error} />
      {load.data && load.data.length === 0 ? <Empty title="No team members yet" /> : null}
      {load.data && load.data.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Team members</caption>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Role</th>
                <th scope="col">Status</th>
                <th scope="col">Two-step</th>
                <th scope="col">Last sign-in</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {load.data.map((user) => {
                const managed = user.role !== "owner" && user.id !== profile.user.id;
                return (
                  <tr key={user.id}>
                    <th scope="row">
                      {user.name}
                      <small className="block">{user.email}</small>
                    </th>
                    <td>
                      {managed ? (
                        <select aria-label={`Role for ${user.name}`} value={user.role}
                          onChange={(e) => void changeRole(user, e.target.value as Assignable)}>
                          <option value="staff">Staff</option>
                          <option value="read_only">Read only</option>
                        </select>
                      ) : (
                        ROLE_LABEL[user.role]
                      )}
                    </td>
                    <td>
                      <Badge tone={user.status === "active" ? "good" : "off"}>
                        {user.status === "active" ? "Active" : "Disabled"}
                      </Badge>
                      {user.must_change_password ? <small className="block">Has not set own password</small> : null}
                    </td>
                    <td>{user.mfa_enabled ? "On" : "Off"}</td>
                    <td>{formatDateTime(user.last_login_at)}</td>
                    <td className="actions">
                      {managed ? (
                        <>
                          <Button variant="secondary" onClick={() => setPending({ kind: "reset-password", user })}>
                            Reset password
                          </Button>
                          {user.mfa_enabled ? (
                            <Button variant="secondary" onClick={() => setPending({ kind: "reset-mfa", user })}>
                              Reset two-step
                            </Button>
                          ) : null}
                          {user.status === "active" ? (
                            <Button variant="danger" onClick={() => setPending({ kind: "disable", user })}>
                              Disable
                            </Button>
                          ) : (
                            <Button variant="secondary" onClick={() => void toggleStatus(user)}>
                              Enable
                            </Button>
                          )}
                        </>
                      ) : (
                        <small>{user.id === profile.user.id ? "You" : "Managed by JasiriHub support"}</small>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : null}

      {creating ? (
        <CreateUserDialog
          onClose={() => setCreating(false)}
          onCreated={(t) => {
            setTemp(t);
            refresh();
          }}
        />
      ) : null}
      {pending?.kind === "reset-password" ? (
        <ConfirmDialog title="Reset password" confirmLabel="Reset password" busy={action.pending} error={action.error}
          message={`Reset the password for ${pending.user.name}? They will be signed out everywhere and get a new temporary password.`}
          onClose={() => { action.clearError(); setPending(null); }} onConfirm={() => void resetPassword(pending.user)} />
      ) : null}
      {pending?.kind === "reset-mfa" ? (
        <ConfirmDialog title="Reset two-step verification" confirmLabel="Reset two-step" busy={action.pending}
          error={action.error}
          message={`Turn off two-step verification for ${pending.user.name}? They can set it up again after signing in.`}
          onClose={() => { action.clearError(); setPending(null); }} onConfirm={() => void resetMfa(pending.user)} />
      ) : null}
      {pending?.kind === "disable" ? (
        <ConfirmDialog title="Disable account" confirmLabel="Disable account" busy={action.pending} error={action.error}
          message={`Disable ${pending.user.name}? They will be signed out and cannot sign in until you enable the account again.`}
          onClose={() => { action.clearError(); setPending(null); }} onConfirm={() => void toggleStatus(pending.user)} />
      ) : null}
    </>
  );
}
