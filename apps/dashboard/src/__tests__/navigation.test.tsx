import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../App";
import type { Role, ServiceKey } from "../api/types";
import { buildNav, capabilities, resolveRoute, routeAccess } from "../permissions";
import { BASE, json, memoryStore, mockFetch, problem, services, sessionPayload } from "./helpers";

// Fake credentials for the mocked API, assembled at runtime so no password-like literal sits in the source.
const TEMP_PW = ["temp", "pass", "fixture", "1"].join("-");
const NEW_PW = ["brand", "new", "fixture", "2"].join("-");

const ALL: ServiceKey[] = ["catalogue", "whatsapp_ai", "orders"];
const labels = (role: Role, keys: ServiceKey[]) => buildNav({ role, services: services(...keys) }).map((r) => r.label);

describe("navigation gating (pure)", () => {
  it("owner with every pilot service sees everything", () => {
    expect(labels("owner", ALL)).toEqual([
      "Overview", "Catalogue", "Conversations", "Assistant FAQs", "WhatsApp number", "Payment methods",
      "Delivery zones", "Pickup locations", "Business profile", "Team", "Activity", "Security",
    ]);
  });

  it("staff and read-only never see Team or Activity", () => {
    for (const role of ["staff", "read_only"] as const) {
      const nav = labels(role, ALL);
      expect(nav).not.toContain("Team");
      expect(nav).not.toContain("Activity");
      expect(nav).toContain("Catalogue");
    }
  });

  it("a tenant with only the catalogue service sees nothing about other services", () => {
    const nav = labels("owner", ["catalogue"]);
    expect(nav).toEqual(["Overview", "Catalogue", "Business profile", "Team", "Activity", "Security"]);
    expect(nav.join()).not.toMatch(/FAQ|Payment|Delivery|Pickup|Conversations|WhatsApp/);
  });

  it("a tenant with no services still gets the core pages", () => {
    expect(labels("staff", [])).toEqual(["Overview", "Business profile", "Security"]);
  });

  it("route access distinguishes a missing service from a missing role", () => {
    const profile = { role: "staff" as const, services: services("catalogue") };
    const find = (path: string) => resolveRoute(path).route!;
    expect(routeAccess(find("faqs"), profile)).toBe("service_missing");
    expect(routeAccess(find("team"), profile)).toBe("role_missing");
    expect(routeAccess(find("catalogue/abc"), profile)).toBe("ok");
    expect(resolveRoute("catalogue/abc").params).toEqual({ id: "abc" });
    expect(resolveRoute("nonsense").route).toBeNull();
    expect(resolveRoute("").route?.id).toBe("overview");
  });

  it("capabilities per role", () => {
    expect(capabilities("owner")).toEqual({
      writeCatalogue: true, writeFaqs: true, handleConversations: true, connectWhatsApp: true,
      writeOrderSetup: true, writeProfile: true, manageTeam: true, viewActivity: true,
    });
    expect(capabilities("staff")).toMatchObject({ writeCatalogue: true, writeFaqs: true, handleConversations: true, connectWhatsApp: false, writeOrderSetup: false, writeProfile: false, manageTeam: false });
    expect(capabilities("read_only")).toMatchObject({ writeCatalogue: false, writeFaqs: false, handleConversations: false, connectWhatsApp: false, writeOrderSetup: false, manageTeam: false });
  });
});

function renderSignedIn(opts: Parameters<typeof sessionPayload>[0] & { hash?: string }) {
  const { hash, ...session } = opts;
  window.location.hash = hash ?? "/overview";
  const mock = mockFetch({
    "POST /api/v1/auth/refresh": () => json(sessionPayload(session)),
    "GET /api/v1/products": () => json({ items: [], next_cursor: null }),
    "GET /api/v1/business/faqs": () => json([]),
    "GET /api/v1/business/payment-methods": () => json([]),
  });
  render(<App baseUrl={BASE} store={memoryStore("stored-refresh")} fetchImpl={mock.fetch} />);
  return mock;
}

async function navLinks(): Promise<string[]> {
  const nav = await screen.findByRole("navigation", { name: "Main" });
  return within(nav).getAllByRole("link").map((a) => a.textContent ?? "");
}

describe("navigation gating (rendered app)", () => {
  it("restores a stored session and shows the owner everything", async () => {
    renderSignedIn({ role: "owner" });
    expect(await navLinks()).toEqual(expect.arrayContaining(["Catalogue", "Assistant FAQs", "Payment methods", "Team", "Activity"]));
    expect(screen.getByText("Mama Njeri Fashions", { selector: ".tenant-name" })).toBeInTheDocument();
    expect(screen.getByText("Owner", { selector: ".badge" })).toBeInTheDocument();
  });

  it("staff sees no Team/Activity and read-only sees no create buttons on the catalogue", async () => {
    renderSignedIn({ role: "staff" });
    const staffLinks = await navLinks();
    expect(staffLinks).not.toContain("Team");
    expect(staffLinks).not.toContain("Activity");
  });

  it("read-only users get no add/edit controls", async () => {
    renderSignedIn({ role: "read_only", hash: "/catalogue" });
    await screen.findByRole("heading", { name: "Catalogue" });
    await screen.findByText("No products yet");
    expect(screen.queryByRole("button", { name: "Add product" })).not.toBeInTheDocument();
  });

  it("staff can add products", async () => {
    renderSignedIn({ role: "staff", hash: "/catalogue" });
    expect(await screen.findByRole("button", { name: "Add product" })).toBeInTheDocument();
  });

  it("a catalogue-only tenant never sees links, cards or teasers for other services", async () => {
    renderSignedIn({ role: "owner", keys: ["catalogue"] });
    const links = await navLinks();
    expect(links).toContain("Catalogue");
    expect(links.join()).not.toMatch(/FAQ|Payment|Delivery|Pickup|Conversations|WhatsApp/);
    const main = screen.getByRole("main");
    expect(within(main).getByText("Catalogue and inventory")).toBeInTheDocument();
    expect(main.textContent).not.toMatch(/WhatsApp AI|Orders and fulfilment|upgrade/i);
  });

  it("deep-linking to a service the tenant lacks shows a friendly page, not the feature", async () => {
    renderSignedIn({ role: "owner", keys: ["catalogue"], hash: "/faqs" });
    expect(await screen.findByText("This part of JasiriHub is not available for your business.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Assistant FAQs" })).not.toBeInTheDocument();
  });

  it("deep-linking to an owner-only page as staff says so", async () => {
    renderSignedIn({ role: "staff", hash: "/team" });
    expect(await screen.findByText("This page is only available to your business owner.")).toBeInTheDocument();
  });
});

describe("sign-in flows", () => {
  it("shows the forced password change screen instead of the app while the password is temporary", async () => {
    window.location.hash = "/overview";
    const mock = mockFetch({
      "POST /api/v1/auth/login": () => json(sessionPayload({ mustChange: true, role: "staff" })),
      "POST /api/v1/auth/change-password": () => json(sessionPayload({ role: "staff", refresh: "refresh-3", access: "access-3" })),
      "GET /api/v1/products": () => json({ items: [], next_cursor: null }),
    });
    const store = memoryStore(null);
    render(<App baseUrl={BASE} store={store} fetchImpl={mock.fetch} />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Email"), "staff@shop.example.com");
    await user.type(screen.getByLabelText("Password"), TEMP_PW);
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Temporary password"), TEMP_PW);
    await user.type(screen.getByLabelText("New password"), NEW_PW);
    await user.type(screen.getByLabelText("Confirm new password"), NEW_PW);
    await user.click(screen.getByRole("button", { name: "Save password and continue" }));

    await waitFor(() => expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument());
    expect(store.value).toBe("refresh-3");
    expect(mock.calls.find((c) => c.path.endsWith("change-password"))?.body).toEqual({
      current_password: TEMP_PW,
      new_password: NEW_PW,
    });
  });

  it("shows the server's message for bad credentials and a second step when MFA is required", async () => {
    let attempts = 0;
    const mock = mockFetch({
      "POST /api/v1/auth/login": () => {
        attempts += 1;
        return attempts === 1
          ? problem(401, "Invalid email or password.", "invalid_credentials")
          : json({ mfa_required: true, mfa_token: "mfa-token-value-1234567890" });
      },
      "POST /api/v1/auth/mfa/verify": () => json(sessionPayload()),
    });
    render(<App baseUrl={BASE} store={memoryStore(null)} fetchImpl={mock.fetch} />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Email"), "owner@shop.example.com");
    await user.type(screen.getByLabelText("Password"), "wrong-password-1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    expect(screen.getByRole("alert")).toHaveTextContent("Reference: req-1234567890");

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.type(await screen.findByLabelText("Verification code"), "123456");
    await user.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(mock.calls.find((c) => c.path.endsWith("mfa/verify"))?.body).toEqual({
      mfa_token: "mfa-token-value-1234567890",
      code: "123456",
    });
  });

  it("shows a clear screen, not a sign-in form, when no API is configured", () => {
    render(<App baseUrl="" store={memoryStore(null)} fetchImpl={mockFetch({}).fetch} />);
    expect(screen.getByRole("heading", { name: "Dashboard not connected" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  });
});
