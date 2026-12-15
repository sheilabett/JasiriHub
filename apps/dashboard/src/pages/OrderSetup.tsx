import { useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { DeliveryZone, StoreLocation } from "../api/types";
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
  TextAreaField,
  TextField,
} from "../components/ui";
import { formatMoney, isMoneyInput } from "../format";

function ZoneDialog({ zone, onClose, onSaved }: { zone?: DeliveryZone; onClose(): void; onSaved(): void }) {
  const { api, profile } = useAuthed();
  const action = useAction();
  const [name, setName] = useState(zone?.name ?? "");
  const [fee, setFee] = useState(zone?.fee ?? "");
  const [notes, setNotes] = useState(zone?.notes ?? "");
  const [active, setActive] = useState(zone?.active ?? true);
  const [feeProblem, setFeeProblem] = useState<string | undefined>();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!isMoneyInput(fee)) {
      setFeeProblem("Enter an amount like 200 or 200.50 (use 0 for free delivery).");
      return;
    }
    setFeeProblem(undefined);
    const body = { name: name.trim(), fee: fee.trim(), notes: notes.trim() || null, active };
    const saved = await action.run(() => (zone ? api.business.updateZone(zone.id, body) : api.business.createZone(body)));
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title={zone ? "Edit delivery zone" : "Add a delivery zone"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Zone name" value={name} required maxLength={100} onChange={(e) => setName(e.target.value)}
          error={fieldError(action.error, "name")} hint="For example: Nairobi CBD, Westlands, Nakuru town." />
        <TextField label={`Delivery fee (${profile.tenant.currency})`} inputMode="decimal" value={fee} required
          onChange={(e) => setFee(e.target.value)} error={feeProblem ?? fieldError(action.error, "fee")} />
        <TextField label="Notes (optional)" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} />
        <CheckField label="Active (offered to customers)" checked={active} onChange={(e) => setActive(e.target.checked)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{zone ? "Save changes" : "Add zone"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function DeliveryZonesPage() {
  const { api, can, profile } = useAuthed();
  const load = useLoad(() => api.business.zones(), [api]);
  const [editing, setEditing] = useState<DeliveryZone | "new" | null>(null);
  return (
    <>
      <PageHeader title="Delivery zones" intro="Where you deliver and what each zone costs. The assistant uses these fees; customers cannot set their own."
        actions={can.writeOrderSetup ? <Button onClick={() => setEditing("new")}>Add zone</Button> : null} />
      {!can.writeOrderSetup ? <Notice>Only the business owner can change delivery zones.</Notice> : null}
      <ErrorNotice error={load.error} />
      {load.loading && !load.data ? <Loading /> : null}
      {load.data && load.data.length === 0 ? <Empty title="No delivery zones yet">Add a zone for each area you deliver to.</Empty> : null}
      {load.data && load.data.length > 0 ? (
        <ul className="list">
          {load.data.map((z) => (
            <li key={z.id} className="list-item">
              <div>
                <strong>{z.name}</strong>
                <small className="block">{formatMoney(z.fee, profile.tenant.currency)}{z.notes ? ` · ${z.notes}` : ""}</small>
              </div>
              <div className="item-side">
                {z.active ? <Badge tone="good">Active</Badge> : <Badge tone="off">Inactive</Badge>}
                {can.writeOrderSetup ? <Button variant="secondary" onClick={() => setEditing(z)}>Edit</Button> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {editing ? <ZoneDialog zone={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => load.reload()} /> : null}
    </>
  );
}

function LocationDialog({ location, onClose, onSaved }: { location?: StoreLocation; onClose(): void; onSaved(): void }) {
  const { api } = useAuthed();
  const action = useAction();
  const [name, setName] = useState(location?.name ?? "");
  const [address, setAddress] = useState(location?.address ?? "");
  const [hours, setHours] = useState(location?.hours ?? "");
  const [pickup, setPickup] = useState(location?.pickup_enabled ?? true);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = { name: name.trim(), address: address.trim(), hours: hours.trim() || null, pickup_enabled: pickup };
    const saved = await action.run(() =>
      location ? api.business.updateLocation(location.id, body) : api.business.createLocation(body),
    );
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title={location ? "Edit pickup location" : "Add a pickup location"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Name" value={name} required maxLength={100} onChange={(e) => setName(e.target.value)}
          error={fieldError(action.error, "name")} />
        <TextField label="Address" value={address} required maxLength={500} onChange={(e) => setAddress(e.target.value)}
          error={fieldError(action.error, "address")} />
        <TextAreaField label="Opening hours (optional)" value={hours} maxLength={1000} onChange={(e) => setHours(e.target.value)} />
        <CheckField label="Customers can collect orders here" checked={pickup} onChange={(e) => setPickup(e.target.checked)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{location ? "Save changes" : "Add location"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function LocationsPage() {
  const { api, can } = useAuthed();
  const load = useLoad(() => api.business.locations(), [api]);
  const [editing, setEditing] = useState<StoreLocation | "new" | null>(null);
  return (
    <>
      <PageHeader title="Pickup locations" intro="Where customers can collect their orders."
        actions={can.writeOrderSetup ? <Button onClick={() => setEditing("new")}>Add location</Button> : null} />
      {!can.writeOrderSetup ? <Notice>Only the business owner can change pickup locations.</Notice> : null}
      <ErrorNotice error={load.error} />
      {load.loading && !load.data ? <Loading /> : null}
      {load.data && load.data.length === 0 ? <Empty title="No pickup locations yet" /> : null}
      {load.data && load.data.length > 0 ? (
        <ul className="list">
          {load.data.map((l) => (
            <li key={l.id} className="list-item list-item-top">
              <div>
                <strong>{l.name}</strong>
                <small className="block">{l.address}</small>
                {l.hours ? <p className="pre">{l.hours}</p> : null}
              </div>
              <div className="item-side">
                {l.pickup_enabled ? <Badge tone="good">Pickup on</Badge> : <Badge tone="off">Pickup off</Badge>}
                {can.writeOrderSetup ? <Button variant="secondary" onClick={() => setEditing(l)}>Edit</Button> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {editing ? <LocationDialog location={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => load.reload()} /> : null}
    </>
  );
}
