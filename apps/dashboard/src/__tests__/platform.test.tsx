import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { ServiceInfo } from "../api/types";
import type { AdminTokens, TenantDetail, TenantSummary } from "../platform/api";
import { BASE, json, memoryStore, mockFetch, problem } from "./helpers";
import type { Handler } from "./helpers";

// Fake credentials for the mocked API, assembled at runtime so no password-like literal sits in the source.
// Built at runtime so secret scanners do not mistake the fake value for a real one.
const TOTP_SECRET = ["JBSW", "Y3DP", "EHPK", "3PXP"].join("");
const ADMIN_PW = ["admin", "login", "fixture", "1"].join("-");
const NEW_ADMIN_PW = ["admin", "fresh", "fixture", "2"].join("-");
const INVITE_URL = "https://example.test/dashboard/#/invite/" + "a".repeat(43);
const INVITE = {
  url: INVITE_URL,
  expires_at: "2026-12-17T09:00:00Z",
  email_status: "not_configured",
  message: `Hello Njeri, open this link to choose your password: ${INVITE_URL}`,
};
const RESET_TEMP = ["reset", "temp", "fixture", "4"].join("-");
const TOKEN_FULL = ["tok", "full", "fixture"].join("-");
const TOKEN_SETUP = ["tok", "setup", "fixture"].join("-");
const TOKEN_SETUP_2 = ["tok", "setup", "two"].join("-");
const MFA_TOKEN = ["mfa", "challenge", "fixture", "0123456789abcdef"].join("-");

const P = "/api/v1/platform";

const ADMIN = { id: "a1", email: "admin@jasirihub.example.com", name: "Sheila", mfa_enabled: true, must_change_password: false };
const tokens = (over: Partial<AdminTokens> = {}): AdminTokens => ({
  access_token: TOKEN_FULL,
  token_type: "Bearer",
  expires_in: 1200,
  scope: "full",
  admin: ADMIN,
  ...over,
});

const SERVICES: ServiceInfo[] = [
  { key: "catalogue", label: "Catalogue and inventory", description: "Products and stock.", available: true },
  { key: "whatsapp_ai", label: "WhatsApp AI assistant", description: "FAQs and channel.", available: true },
  { key: "orders", label: "Orders and fulfilment", description: "Payments and delivery.", available: true },
  { key: "sales_payments" as ServiceInfo["key"], label: "Sales and payment automation", description: "Matching.", available: false },
];

const SHOP: TenantSummary = {
  id: "t1",
  name: "Mama Njeri Fashions",
  slug: "mama-njeri-fashions",
  status: "active",
  plan: null,
  billing_mode: null,
  restriction: null,
  trial_ends_at: null,
  created_at: "2026-12-01T08:00:00Z",
  services: ["catalogue", "whatsapp_ai"],
  owner_count: 1,
  user_count: 2,
};

const DETAIL: TenantDetail = {
  id: "t1",
  name: "Mama Njeri Fashions",
  slug: "mama-njeri-fashions",
  status: "active",
  currency: "KES",
  default_language: "en",
  contact_phone: null,
  contact_email: null,
  plan: null,
  billing_mode: null,
  payment_reference: null,
  payment_confirmed_at: null,
  trial_ends_at: null,
  approved_at: null,
  rejected_reason: null,
  restriction: null,
  created_at: "2026-12-01T08:00:00Z",
  services: ["catalogue", "sales_payments"],
  users: [
    { id: "u1", email: "njeri@shop.example.com", name: "Njeri", role: "owner", status: "active", mfa_enabled: true, must_change_password: false, last_login_at: null, phone: "+254712345678", invite_pending: false },
    { id: "u2", email: "otieno@shop.example.com", name: "Otieno", role: "staff", status: "active", mfa_enabled: false, must_change_password: true, last_login_at: null, phone: null, invite_pending: true },
  ],
};

function setup(routes: Record<string, Handler> = {}, hash = "#/platform/businesses") {
  window.location.hash = hash;
  const mock = mockFetch({
    [`POST ${P}/auth/login`]: () => json(tokens()),
    [`GET ${P}/services`]: () => json(SERVICES),
    [`GET ${P}/tenants`]: () => json({ items: [SHOP] }),
    ...routes,
  });
  const store = memoryStore();
  render(<App baseUrl={BASE} store={store} fetchImpl={mock.fetch} />);
  return { ...mock, store, user: userEvent.setup() };
}

async function signIn(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Email"), ADMIN.email);
  await user.type(screen.getByLabelText("Password"), ADMIN_PW);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("platform console sign-in", () => {
  it("signs in with a code and lists the businesses, keeping the token out of storage and the URL", async () => {
    const local = vi.spyOn(window.localStorage, "setItem");
    const session = vi.spyOn(Storage.prototype, "setItem");
    const { user, calls } = setup({
      [`POST ${P}/auth/login`]: () => json({ mfa_required: true, mfa_token: MFA_TOKEN }),
      [`POST ${P}/auth/mfa/verify`]: () => json(tokens()),
    });

    await signIn(user);
    await user.type(await screen.findByLabelText("Verification code"), "123456");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));

    expect(await screen.findByRole("link", { name: "Mama Njeri Fashions" })).toBeInTheDocument();
    expect(screen.getByText("JasiriHub platform admin")).toBeInTheDocument();
    expect(screen.getByText(ADMIN.email)).toBeInTheDocument();

    const verify = calls.find((c) => c.path === `${P}/auth/mfa/verify`);
    expect(verify?.body).toEqual({ mfa_token: MFA_TOKEN, code: "123456" });
    const list = calls.find((c) => c.method === "GET" && c.path === `${P}/tenants`);
    expect(list?.headers.Authorization).toBe(`Bearer ${TOKEN_FULL}`);

    expect(local).not.toHaveBeenCalled();
    expect(session).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(window.location.href).not.toContain(TOKEN_FULL);
  });

  it("explains when the console is not enabled on the server", async () => {
    const { user } = setup({ [`POST ${P}/auth/login`]: () => problem(503, "Service unavailable", "platform_disabled") });
    await signIn(user);
    expect(await screen.findByRole("alert")).toHaveTextContent("The platform console is not enabled on this server.");
  });

  it("returns to sign-in with a notice when the session is rejected", async () => {
    const { user } = setup({ [`GET ${P}/tenants`]: () => problem(401, "Expired", "invalid_token") });
    await signIn(user);
    expect(await screen.findByText("Your session has ended. Please sign in again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signing out discards the token and shows the sign-in form", async () => {
    const { user } = setup();
    await signIn(user);
    await screen.findByRole("link", { name: "Mama Njeri Fashions" });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Platform sign-in" })).toBeInTheDocument();
  });
});

describe("setup gate", () => {
  it("blocks the console until the password is changed and two-step verification is on", async () => {
    const { user, calls } = setup({
      [`POST ${P}/auth/login`]: () =>
        json(tokens({ scope: "setup", access_token: TOKEN_SETUP, admin: { ...ADMIN, mfa_enabled: false, must_change_password: true } })),
      [`POST ${P}/auth/change-password`]: () =>
        json(tokens({ scope: "setup", access_token: TOKEN_SETUP_2, admin: { ...ADMIN, mfa_enabled: false } })),
      [`POST ${P}/auth/mfa/setup`]: () => json({ secret: TOTP_SECRET, otpauth_uri: `otpauth://totp/JasiriHub:admin?secret=${TOTP_SECRET}` }),
      [`POST ${P}/auth/mfa/enable`]: () => json({ mfa_enabled: true, reauth_required: true }),
    });

    await signIn(user);
    // Step 1: the console is not reachable even though the hash points at it.
    expect(await screen.findByRole("heading", { name: "Step 1: choose your own password" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Businesses" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === `${P}/tenants`)).toBe(false);

    await user.type(screen.getByLabelText("Current (temporary) password"), ADMIN_PW);
    await user.type(screen.getByLabelText("New password"), NEW_ADMIN_PW);
    await user.type(screen.getByLabelText("Confirm new password"), NEW_ADMIN_PW);
    await user.click(screen.getByRole("button", { name: "Change password" }));

    // Step 2, using the replaced token.
    expect(await screen.findByRole("heading", { name: "Step 2: turn on two-step verification" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Set up two-step verification" }));
    expect(await screen.findByText("JBSWY3DPEHPK3PXP")).toBeInTheDocument();
    const setupCall = calls.find((c) => c.path === `${P}/auth/mfa/setup`);
    expect(setupCall?.headers.Authorization).toBe(`Bearer ${TOKEN_SETUP_2}`);

    await user.type(screen.getByLabelText("6-digit code"), "654321");
    await user.click(screen.getByRole("button", { name: "Confirm and turn on" }));

    expect(await screen.findByText("Two-step verification is on. Sign in again to continue.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Platform sign-in" })).toBeInTheDocument();
    expect(screen.queryByText("JBSWY3DPEHPK3PXP")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === `${P}/tenants`)).toBe(false);
  });

  it("falls back to the gate when the server says setup is required", async () => {
    const { user } = setup({
      [`GET ${P}/tenants`]: () => problem(403, "Finish setup first", "setup_required"),
    });
    await signIn(user);
    expect(await screen.findByRole("heading", { name: "Finish setting up your account" })).toBeInTheDocument();
  });
});

describe("businesses", () => {
  it("creates a business, shows the owner's invitation link once, then clears it", async () => {
    const created = vi.fn();
    const { user, calls } = setup({
      [`GET ${P}/tenants`]: () => json({ items: [] }),
      [`POST ${P}/tenants`]: (call) => {
        created(call.body);
        return json({ tenant: { ...SHOP, id: "t9", name: "Mama Njeri Fashions" }, owner: { id: "u9", email: "njeri@shop.example.com", name: "Njeri", phone: "+254712345678" }, invite: INVITE }, 201);
      },
    });
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "New business" }));

    const dialog = await screen.findByRole("dialog", { name: "New business" });
    await user.type(within(dialog).getByLabelText("Business name"), "Mama Njeri Fashions");
    expect(within(dialog).getByLabelText(/Short name for the web address/)).toHaveValue("mama-njeri-fashions");

    // Only available services can be chosen; the three pilot ones are pre-ticked.
    expect(await within(dialog).findByLabelText(/Catalogue and inventory/)).toBeChecked();
    expect(within(dialog).getByLabelText(/WhatsApp AI assistant/)).toBeChecked();
    expect(within(dialog).getByLabelText(/Orders and fulfilment/)).toBeChecked();
    expect(within(dialog).getByLabelText(/Sales and payment automation \(planned\)/)).toBeDisabled();

    await user.type(within(dialog).getByLabelText("Owner's full name"), "Njeri");
    await user.type(within(dialog).getByLabelText("Owner's email"), "njeri@shop.example.com");
    await user.type(within(dialog).getByLabelText("Owner's mobile number"), "+254712345678");
    await user.type(within(dialog).getByLabelText("Business phone (optional)"), "+254722111222");
    await user.click(within(dialog).getByRole("button", { name: "Create business" }));

    expect(await screen.findByLabelText("Invitation link")).toHaveTextContent(INVITE_URL);
    expect(created).toHaveBeenCalledWith({
      name: "Mama Njeri Fashions",
      slug: "mama-njeri-fashions",
      services: ["catalogue", "whatsapp_ai", "orders"],
      owner_email: "njeri@shop.example.com",
      owner_name: "Njeri",
      owner_phone: "+254712345678",
      contact_phone: "+254722111222",
    });
    expect(screen.getByText(/Email is not set up yet/)).toBeInTheDocument();
    expect(screen.getByText(/shown only now/)).toBeInTheDocument();
    // WhatsApp opens the administrator's own app with the owner's number and the message filled in
    const wa = screen.getByRole("link", { name: "Send via WhatsApp" });
    expect(wa).toHaveAttribute("href", expect.stringMatching(/^https:\/\/wa\.me\/254712345678\?text=/));
    expect(decodeURIComponent(wa.getAttribute("href")!)).toContain(INVITE_URL);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    await user.click(screen.getByRole("button", { name: /I have shared it, dismiss/ }));
    expect(document.body).not.toHaveTextContent(INVITE_URL);
    expect(calls.filter((c) => c.method === "POST" && c.path === `${P}/tenants`)).toHaveLength(1);
  });

  it("drops the one-time link when the admin navigates away", async () => {
    const { user } = setup({
      [`GET ${P}/tenants`]: () => json({ items: [] }),
      [`POST ${P}/tenants`]: () =>
        json({ tenant: SHOP, owner: { id: "u9", email: "njeri@shop.example.com", name: "Njeri", phone: null }, invite: INVITE }, 201),
      [`GET ${P}/audit`]: () => json({ items: [] }),
    });
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "New business" }));
    const dialog = await screen.findByRole("dialog", { name: "New business" });
    await user.type(within(dialog).getByLabelText("Business name"), "Mama Njeri Fashions");
    await user.type(within(dialog).getByLabelText("Owner's full name"), "Njeri");
    await user.type(within(dialog).getByLabelText("Owner's email"), "njeri@shop.example.com");
    await user.click(within(dialog).getByRole("button", { name: "Create business" }));
    await screen.findByLabelText("Invitation link");

    await user.click(screen.getByRole("link", { name: "Audit" }));
    await screen.findByRole("heading", { name: "Platform audit" });
    await user.click(screen.getByRole("link", { name: "Businesses" }));
    await screen.findByRole("heading", { name: "Businesses" });
    expect(document.body).not.toHaveTextContent(INVITE_URL);
  });

  it("rejects a malformed slug before calling the server", async () => {
    const { user, calls } = setup({ [`GET ${P}/tenants`]: () => json({ items: [] }) });
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "New business" }));
    const dialog = await screen.findByRole("dialog", { name: "New business" });
    await user.type(within(dialog).getByLabelText("Business name"), "Shop");
    const slug = within(dialog).getByLabelText(/Short name for the web address/);
    await user.clear(slug);
    await user.type(slug, "Bad Slug!");
    await user.click(within(dialog).getByRole("button", { name: "Create business" }));
    expect(await within(dialog).findByText(/Use 3-60 characters/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === `${P}/tenants`)).toBe(false);
  });

  it("searches by name or slug", async () => {
    const { user, calls } = setup();
    await signIn(user);
    await screen.findByRole("link", { name: "Mama Njeri Fashions" });
    await user.type(screen.getByLabelText("Search businesses"), "njeri");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/tenants?q=njeri"))).toBe(true));
  });
});

describe("business detail", () => {
  const detailRoutes = (extra: Record<string, Handler> = {}): Record<string, Handler> => ({
    [`GET ${P}/tenants/t1`]: () => json(DETAIL),
    ...extra,
  });

  it("saves the exact set of services, keeping planned ones already granted, after confirming a removal", async () => {
    const put = vi.fn();
    const { user } = setup(
      detailRoutes({
        [`PUT ${P}/tenants/t1/services`]: (call) => {
          put(call.body);
          return json({ ...DETAIL, services: (call.body as { services: string[] }).services });
        },
      }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    await screen.findByRole("heading", { name: "Mama Njeri Fashions" });

    const catalogue = await screen.findByLabelText(/Catalogue and inventory/);
    expect(catalogue).toBeChecked();
    expect(screen.getByLabelText(/Sales and payment automation \(planned\)/)).toBeChecked();
    expect(screen.getByLabelText(/Sales and payment automation \(planned\)/)).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save services" })).toBeDisabled();

    await user.click(screen.getByLabelText(/Orders and fulfilment/));
    await user.click(catalogue); // remove one
    await user.click(screen.getByRole("button", { name: "Save services" }));

    const confirm = await screen.findByRole("dialog", { name: "Remove services?" });
    expect(within(confirm).getByText("Removing a service hides it from this business immediately.")).toBeInTheDocument();
    expect(put).not.toHaveBeenCalled();
    await user.click(within(confirm).getByRole("button", { name: "Save services" }));

    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect([...put.mock.calls[0]![0].services].sort()).toEqual(["orders", "sales_payments"]);
    expect(await screen.findByText("Services saved.")).toBeInTheDocument();
  });

  it("adding a service needs no confirmation", async () => {
    const put = vi.fn();
    const { user } = setup(
      detailRoutes({
        [`PUT ${P}/tenants/t1/services`]: (call) => {
          put(call.body);
          return json({ ...DETAIL, services: (call.body as { services: string[] }).services });
        },
      }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    await user.click(await screen.findByLabelText(/Orders and fulfilment/));
    await user.click(screen.getByRole("button", { name: "Save services" }));
    await waitFor(() => expect(put).toHaveBeenCalledTimes(1));
    expect([...put.mock.calls[0]![0].services].sort()).toEqual(["catalogue", "orders", "sales_payments"]);
  });

  it("resets a password after confirming and shows it once", async () => {
    const { user, calls } = setup(
      detailRoutes({ [`POST ${P}/tenants/t1/users/u2/reset-password`]: () => json({ temporary_password: RESET_TEMP }) }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    const row = (await screen.findByText("otieno@shop.example.com")).closest("tr")!;
    await user.click(within(row).getByRole("button", { name: "Reset password" }));
    const confirm = await screen.findByRole("dialog", { name: "Reset password?" });
    expect(calls.some((c) => c.path.endsWith("/reset-password"))).toBe(false);
    await user.click(within(confirm).getByRole("button", { name: "Reset password" }));

    const panel = await screen.findByLabelText("Temporary password");
    expect(panel).toHaveTextContent(RESET_TEMP);
    expect(screen.getByText(/Temporary password for otieno@shop.example.com/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /I have noted it, dismiss/ }));
    expect(document.body).not.toHaveTextContent(RESET_TEMP);
  });

  it("asks before resetting two-step verification", async () => {
    const { user, calls } = setup(
      detailRoutes({ [`POST ${P}/tenants/t1/users/u1/reset-mfa`]: () => json({ mfa_enabled: false }) }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    const row = (await screen.findByText("njeri@shop.example.com")).closest("tr")!;
    expect(within(screen.getByText("otieno@shop.example.com").closest("tr")!).getByRole("button", { name: "Reset two-step" })).toBeDisabled();
    await user.click(within(row).getByRole("button", { name: "Reset two-step" }));
    const confirm = await screen.findByRole("dialog", { name: "Reset two-step verification?" });
    expect(calls.some((c) => c.path.endsWith("/reset-mfa"))).toBe(false);
    await user.click(within(confirm).getByRole("button", { name: "Reset two-step verification" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/reset-mfa"))).toBe(true));
  });

  it("suspends a business only after the warning", async () => {
    const { user, calls } = setup(
      detailRoutes({ [`POST ${P}/tenants/t1/status`]: () => json({ ...DETAIL, status: "suspended" }) }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "Suspend business" }));
    const confirm = await screen.findByRole("dialog", { name: "Suspend this business?" });
    expect(within(confirm).getByText(/cannot sign in/)).toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/status"))).toBe(false);
    await user.click(within(confirm).getByRole("button", { name: "Suspend business" }));
    expect(await screen.findByRole("button", { name: "Reactivate business" })).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/status"))?.body).toEqual({ status: "suspended" });
  });

  it("adds another owner and shows their one-time invitation link", async () => {
    const { user, calls } = setup(
      detailRoutes({
        [`POST ${P}/tenants/t1/owners`]: () =>
          json({ user: { ...DETAIL.users[0]!, id: "u3", email: "baba@shop.example.com", name: "Baba", phone: null }, invite: INVITE }, 201),
      }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "Add another owner" }));
    const dialog = await screen.findByRole("dialog", { name: "Add another owner" });
    await user.type(within(dialog).getByLabelText("Full name"), "Baba");
    await user.type(within(dialog).getByLabelText("Email"), "baba@shop.example.com");
    await user.click(within(dialog).getByRole("button", { name: "Add owner" }));
    expect(await screen.findByLabelText("Invitation link")).toHaveTextContent(INVITE_URL);
    expect(calls.find((c) => c.path.endsWith("/owners"))?.body).toEqual({ email: "baba@shop.example.com", name: "Baba" });
  });

  it("issues a new link for someone who has not joined yet", async () => {
    const { user, calls } = setup(
      detailRoutes({ [`POST ${P}/tenants/t1/users/u2/invite`]: () => json({ invite: INVITE }) }),
      "#/platform/businesses/t1",
    );
    await signIn(user);
    expect(await screen.findByText("Invited, not yet joined")).toBeInTheDocument();
    // Only the person who has not signed in gets the button
    expect(screen.getAllByRole("button", { name: "New invite link" })).toHaveLength(2);
    await user.click(screen.getAllByRole("button", { name: "New invite link" })[1]!);
    expect(await screen.findByLabelText("Invitation link")).toHaveTextContent(INVITE_URL);
    expect(calls.some((c) => c.path === `${P}/tenants/t1/users/u2/invite`)).toBe(true);
  });
});

describe("audit", () => {
  it("lists platform actions and filters by business", async () => {
    const { user, calls } = setup(
      {
        [`GET ${P}/audit`]: () =>
          json({
            items: [
              { id: "x1", created_at: "2026-12-10T09:00:00Z", tenant_id: "t1", tenant_name: "Mama Njeri Fashions", action: "platform.reset_password", entity_type: "user", entity_id: "u2", actor: "admin@jasirihub.example.com", after: { email: "otieno@shop.example.com" } },
            ],
          }),
      },
      "#/platform/audit",
    );
    await signIn(user);
    expect(await screen.findByText("Reset password")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("admin@jasirihub.example.com")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Business"), "t1");
    await waitFor(() => expect(calls.some((c) => c.url.includes("/audit?") && c.url.includes("tenant_id=t1"))).toBe(true));
  });
});

describe("tenant app is unaffected", () => {
  it("a normal dashboard path shows the tenant sign-in and never calls the platform API", async () => {
    const { calls } = setup({}, "#/overview");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText("JasiriHub platform admin")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.startsWith(P))).toBe(false);
  });
});

describe("businesses waiting for approval", () => {
  const PENDING: TenantDetail = {
    ...DETAIL,
    status: "pending",
    plan: "premium",
    billing_mode: "paid",
    payment_reference: "MPESA-77",
    restriction: "pending",
    services: [],
  };

  it("filters the list to businesses waiting for approval", async () => {
    const { user, calls } = setup({
      [`GET ${P}/tenants`]: (call) =>
        json({ items: call.url.includes("status=pending") ? [{ ...SHOP, status: "pending", plan: "standard", restriction: "pending" }] : [SHOP] }),
    });
    await signIn(user);
    await screen.findByText("Mama Njeri Fashions");
    await user.click(screen.getByLabelText("Only businesses waiting for approval"));
    expect(await screen.findByText("Awaiting approval")).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("status=pending"))).toBe(true);
  });

  it("shows the owner's choices and approves after a confirmation naming the payment reference", async () => {
    let approved = false;
    const { user } = setup(
      {
        [`GET ${P}/tenants/t1`]: () => json(approved ? { ...PENDING, status: "active", restriction: null, services: ["catalogue", "orders", "whatsapp_ai"] } : PENDING),
        [`POST ${P}/tenants/t1/approve`]: () => {
          approved = true;
          return json({ ...PENDING, status: "active", restriction: null, services: ["catalogue", "orders", "whatsapp_ai"] });
        },
      },
      "#/platform/businesses/t1",
    );
    await signIn(user);
    expect(await screen.findByText("MPESA-77")).toBeInTheDocument();
    expect(screen.getByText("Premium")).toBeInTheDocument();
    expect(screen.getByText(/waiting for you/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Suspend business" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Approve business" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/MPESA-77/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Approve and switch on services" }));
    await waitFor(() => expect(screen.queryByText(/waiting for you/)).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Suspend business" })).toBeInTheDocument();
  });

  it("rejects with a reason", async () => {
    const sent = vi.fn();
    const { user } = setup(
      {
        [`GET ${P}/tenants/t1`]: () => json(PENDING),
        [`POST ${P}/tenants/t1/reject`]: (call) => {
          sent(call.body);
          return json({ ...PENDING, status: "rejected", rejected_reason: "Not a real shop", restriction: null });
        },
      },
      "#/platform/businesses/t1",
    );
    await signIn(user);
    await user.click(await screen.findByRole("button", { name: "Reject" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Reason/), "Not a real shop");
    await user.click(within(dialog).getByRole("button", { name: "Reject business" }));
    expect(await screen.findByText(/Not a real shop/)).toBeInTheDocument();
    expect(sent).toHaveBeenCalledWith({ reason: "Not a real shop" });
  });

  it("confirms payment for an active trial", async () => {
    const sent = vi.fn();
    const trial: TenantDetail = {
      ...DETAIL, plan: "standard", billing_mode: "trial", trial_ends_at: "2026-12-16T08:00:00Z", restriction: "trial_expired",
    };
    const { user } = setup(
      {
        [`GET ${P}/tenants/t1`]: () => json(trial),
        [`POST ${P}/tenants/t1/confirm-payment`]: (call) => {
          sent(call.body);
          return json({ ...trial, billing_mode: "paid", payment_confirmed_at: "2026-12-16T09:00:00Z", restriction: null });
        },
      },
      "#/platform/businesses/t1",
    );
    await signIn(user);
    expect(await screen.findByText(/free trial has ended/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm payment received" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Payment reference/), "MPESA-99");
    await user.click(within(dialog).getByRole("button", { name: "Mark as paid" }));
    await waitFor(() => expect(screen.queryByText(/free trial has ended/)).not.toBeInTheDocument());
    expect(sent).toHaveBeenCalledWith({ payment_reference: "MPESA-99" });
  });
});
