/**
 * Runs the dashboard's real typed client against a REAL running API. Skipped unless REAL_API_URL is set,
 * so it never runs in CI. See README ("Checking against a real API"). It creates data in whatever
 * database the API points at: use a scratch database only.
 *
 *   REAL_API_URL=http://localhost:8000 REAL_NEW_PASSWORD='<a long scratch password>' \
 *   REAL_OWNER_EMAIL=... REAL_OWNER_TEMP=... REAL_CAT_EMAIL=... REAL_CAT_TEMP=... npx vitest run real-api
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../App";
import { ApiClient } from "../api/client";
import { createApi } from "../api/endpoints";
import type { Api } from "../api/endpoints";
import { ApiError } from "../api/errors";
import type { AuthSuccess } from "../api/types";
import { memoryStore } from "./helpers";

// Node's process.env without pulling Node typings into the browser-oriented tsconfig.
const env = (globalThis as unknown as { process: { env: Record<string, string | undefined> } }).process.env;
const BASE = env.REAL_API_URL ?? "";
// The password the test sets after the forced first-time change (scratch tenants only). Supplied by the
// caller so no password literal lives in the repository.
const NEW_PASSWORD = env.REAL_NEW_PASSWORD ?? "";

interface Actor {
  api: Api;
  client: ApiClient;
  store: ReturnType<typeof memoryStore>;
  session: AuthSuccess;
}

async function rejection(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
  throw new Error("expected the call to be rejected");
}

/** Sign in, handling the forced first-time password change. Re-runnable: falls back to the changed password. */
async function signIn(email: string, temp: string | undefined, expectForced: boolean): Promise<Actor> {
  const store = memoryStore(null);
  const client = new ApiClient({ baseUrl: BASE, store });
  const api = createApi(client);
  let result;
  try {
    result = await api.auth.login(email, temp ?? NEW_PASSWORD);
  } catch {
    result = await api.auth.login(email, NEW_PASSWORD);
  }
  if ("mfa_required" in result) throw new Error("unexpected MFA challenge");
  client.adopt(result);
  let session = result;
  if (session.must_change_password) {
    if (expectForced) {
      const blocked = await rejection(api.business.profile());
      expect([blocked.status, blocked.code]).toEqual([403, "password_change_required"]);
    }
    session = await api.auth.changePassword(temp ?? NEW_PASSWORD, NEW_PASSWORD);
    client.adopt(session);
    expect(session.must_change_password).toBe(false);
  }
  return { api, client, store, session };
}

describe.skipIf(!BASE || !NEW_PASSWORD)("dashboard client against a real API", () => {
  const stamp = Date.now();
  const staffEmail = `staff${stamp}@demo.example.com`;
  const viewerEmail = `viewer${stamp}@demo.example.com`;
  let owner: Actor;

  it("owner: forced password change, then the full pilot service set", async () => {
    owner = await signIn(env.REAL_OWNER_EMAIL ?? "", env.REAL_OWNER_TEMP, true);
    expect(owner.session.role).toBe("owner");
    expect(owner.session.services.map((s) => s.key).sort()).toEqual(["catalogue", "orders", "whatsapp_ai"]);
    expect((await owner.api.business.profile()).slug).toMatch(/^[a-z0-9-]+$/);
  });

  it("owner creates staff and read-only users; creation is role based (owners cannot be created)", async () => {
    const staff = await owner.api.business.createUser({ email: staffEmail, name: "Real Staff", role: "staff" });
    const viewer = await owner.api.business.createUser({ email: viewerEmail, name: "Real Viewer", role: "read_only" });
    expect(staff.temporary_password.length).toBeGreaterThanOrEqual(16);
    expect(viewer.role).toBe("read_only");
    env.REAL_STAFF_TEMP = staff.temporary_password;
    env.REAL_VIEWER_TEMP = viewer.temporary_password;

    const err = await rejection(
      owner.client.request("POST", "/api/v1/business/users", {
        body: { email: `boss${stamp}@demo.example.com`, name: "Boss", role: "owner" },
      }),
    );
    expect(err.status).toBe(422);
    expect(Object.keys(err.fieldErrors)).toContain("role");
  });

  it("staff: forced change, catalogue write with money as strings, ledgered stock, 409 on oversell", async () => {
    const staff = await signIn(staffEmail, env.REAL_STAFF_TEMP, true);
    expect(staff.session.role).toBe("staff");

    const product = await staff.api.catalogue.createProduct({
      name: `Real jeans ${stamp}`, description: null, category: "Bottoms", meta_catalogue_item_id: null, active: true,
    });
    const variant = await staff.api.catalogue.createVariant(product.id, {
      sku: `REAL-${stamp}`, size: "32", colour: "Black", style: null, price: "2500.10", initial_stock: 5, active: true,
    });
    expect(variant.price).toBe("2500.10"); // exact decimal string round trip
    expect(variant.available_qty).toBe(5);

    const after = await staff.api.catalogue.adjustStock(product.id, variant.id, { delta: -2, reason: "damage", note: "water" });
    expect(after.stock_qty).toBe(3);
    const oversell = await rejection(staff.api.catalogue.adjustStock(product.id, variant.id, { delta: -9, reason: "adjustment", note: null }));
    expect([oversell.status, oversell.code]).toEqual([409, "insufficient_stock"]);

    const moves = await staff.api.catalogue.movements(product.id, variant.id, { limit: 10 });
    expect(moves.items.map((m) => [m.delta, m.quantity_after, m.reason])).toEqual([[-2, 3, "damage"], [5, 5, "opening"]]);

    const repriced = await staff.api.catalogue.updateVariant(product.id, variant.id, { price: "2700.00" });
    expect(repriced.price).toBe("2700.00");

    // staff are not owners
    for (const attempt of [
      () => staff.api.business.users(),
      () => staff.api.business.createPaymentMethod({ type: "cash_on_delivery", label: "COD", details: {}, instructions_en: null, instructions_sw: null, requires_reference: false, enabled: true, sort_order: 0 }),
      () => staff.api.business.updateProfile({ name: "Hijacked" }),
    ]) {
      const e = await rejection(attempt());
      expect([e.status, e.code]).toEqual([403, "forbidden"]);
    }
    const faq = await staff.api.business.createFaq({ language: "sw", question: "Mnaleta?", answer: "Ndio.", active: true });
    expect(faq.language).toBe("sw");
  });

  it("catalogue pagination with the real cursor", async () => {
    for (let i = 0; i < 3; i += 1) {
      await owner.api.catalogue.createProduct({ name: `Page ${stamp} ${i}`, description: null, category: null, meta_catalogue_item_id: null, active: true });
    }
    const first = await owner.api.catalogue.products({ q: `Page ${stamp}`, limit: 2 });
    expect(first.items).toHaveLength(2);
    expect(first.next_cursor).toBeTruthy();
    const second = await owner.api.catalogue.products({ q: `Page ${stamp}`, limit: 2, cursor: first.next_cursor });
    expect(second.items).toHaveLength(1);
    expect(second.next_cursor).toBeNull();
  });

  it("read-only user can read the catalogue but not change it", async () => {
    const viewer = await signIn(viewerEmail, env.REAL_VIEWER_TEMP, true);
    expect((await viewer.api.catalogue.products({ limit: 5 })).items.length).toBeGreaterThan(0);
    const e = await rejection(viewer.api.catalogue.createProduct({ name: "x", description: null, category: null, meta_catalogue_item_id: null, active: true }));
    expect([e.status, e.code]).toEqual([403, "forbidden"]);
  });

  it("owner order setup: payment method, zone, location, and a payout change shows up in the audit log", async () => {
    const pm = await owner.api.business.createPaymentMethod({
      type: "mpesa_till", label: "Till", details: { till_number: "111111" }, instructions_en: "Pay to till 111111",
      instructions_sw: "Lipa till 111111", requires_reference: true, enabled: true, sort_order: 1,
    });
    await owner.api.business.updatePaymentMethod(pm.id, { details: { till_number: "222222" } });
    const zone = await owner.api.business.createZone({ name: `Zone ${stamp}`, fee: "150", active: true, notes: null });
    expect(zone.fee).toBe("150.00"); // the server normalises; the client never did arithmetic
    await owner.api.business.createLocation({ name: "Main", address: "Moi Avenue", pickup_enabled: true, hours: null });
    const logs = await owner.api.business.auditLogs({ limit: 50, action: "payment_method.payout_change" });
    expect(logs.items[0]?.before).toMatchObject({ details: { till_number: "111111" } });
    expect(logs.items[0]?.after).toMatchObject({ details: { till_number: "222222" } });
    const bad = await rejection(owner.api.business.createPaymentMethod({
      type: "mpesa_paybill", label: "Bad", details: { paybill_number: "12" }, instructions_en: null, instructions_sw: null,
      requires_reference: false, enabled: true, sort_order: 0,
    }));
    expect(bad.status).toBe(422);
  });

  it("owner resets a team member's password and the member is signed out", async () => {
    const users = await owner.api.business.users();
    const staff = users.find((u) => u.email === staffEmail);
    expect(staff).toBeDefined();
    const staffActor = await signIn(staffEmail, undefined, false);
    const reset = await owner.api.business.resetPassword(staff!.id);
    expect(reset.temporary_password).toBeTruthy();
    const e = await rejection(staffActor.client.restore().then((s) => (s ? Promise.reject(new Error("still signed in")) : Promise.reject(new ApiError({ status: 401, message: "signed out" })))));
    expect(e.status).toBe(401);
  });

  it("refresh rotation against the real server: new token works, replaying the old one signs out", async () => {
    const actor = await signIn(env.REAL_OWNER_EMAIL ?? "", undefined, false);
    const first = actor.store.value;
    const restored = await actor.client.restore();
    expect(restored).not.toBeNull();
    expect(actor.store.value).not.toBe(first); // rotated and persisted

    const replay = new ApiClient({ baseUrl: BASE, store: memoryStore(first) });
    expect(await replay.restore()).toBeNull(); // replayed (old) token is rejected
  });

  it("UI: the real screens render real data (sign-in form, catalogue, product, team, activity, payments)", async () => {
    window.location.hash = "/overview";
    render(<App baseUrl={BASE} store={memoryStore(null)} />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Email"), env.REAL_OWNER_EMAIL ?? "");
    await user.type(screen.getByLabelText("Password"), NEW_PASSWORD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const nav = await screen.findByRole("navigation", { name: "Main" }, { timeout: 8000 });
    expect(within(nav).getByText("Team")).toBeInTheDocument();

    window.location.hash = "/catalogue";
    const link = await screen.findByRole("link", { name: new RegExp(`Real jeans ${stamp}`) }, { timeout: 8000 });
    await user.click(link);
    expect(await screen.findByText("KES 2,700.00", undefined, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByText(`SKU REAL-${stamp}`)).toBeInTheDocument();

    window.location.hash = "/team";
    // earlier runs may have left several "Real Staff" rows behind
    expect((await screen.findAllByText("Real Staff", undefined, { timeout: 8000 })).length).toBeGreaterThan(0);
    expect(screen.getByText("You")).toBeInTheDocument(); // the signed-in owner's own row has no management actions

    window.location.hash = "/payment-methods";
    expect((await screen.findAllByText("Till", undefined, { timeout: 8000 })).length).toBeGreaterThan(0);

    window.location.hash = "/activity";
    await waitFor(() => expect(document.querySelectorAll(".timeline-alert").length).toBeGreaterThan(0), { timeout: 8000 });
    const alert = document.querySelector(".timeline-alert") as HTMLElement;
    expect(within(alert).getByText("Payout details")).toBeInTheDocument(); // the warning badge
    expect(alert.textContent).toMatch(/111111.*222222/); // readable before -> after summary
  }, 30000);

  it("a catalogue-only tenant is told so and is refused the other services", async () => {
    const cat = await signIn(env.REAL_CAT_EMAIL ?? "", env.REAL_CAT_TEMP, true);
    expect(cat.session.services.map((s) => s.key)).toEqual(["catalogue"]);
    for (const attempt of [() => cat.api.business.faqs(), () => cat.api.business.paymentMethods(), () => cat.api.business.zones()]) {
      const e = await rejection(attempt());
      expect([e.status, e.code]).toEqual([403, "service_not_enabled"]);
    }
    expect((await cat.api.catalogue.products({ limit: 5 })).items).toBeDefined();
  });
});
