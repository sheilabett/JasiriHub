import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import App from "../App";
import { BASE, json, memoryStore, mockFetch, problem, sessionPayload } from "./helpers";

const PLANS = {
  plans: [
    { key: "standard", label: "Standard", description: "Catalogue and WhatsApp.", price: "KES 1,000 / month", services: ["Catalogue and inventory", "WhatsApp AI assistant"] },
    { key: "premium", label: "Premium", description: "Adds orders.", price: "KES 2,500 / month", services: ["Catalogue and inventory", "WhatsApp AI assistant", "Orders and fulfilment"] },
  ],
  payment_instructions: "Pay to M-Pesa till 123456",
  trial_hours: 24,
};

afterEach(() => {
  window.location.hash = "";
});

async function fill(user: ReturnType<typeof userEvent.setup>, password = "Abcdef", confirm = "Abcdef") {
  await user.type(await screen.findByLabelText("Business name"), "Mama Njeri Fashions");
  await user.type(screen.getByLabelText("Your full name"), "Njeri Wanjiru");
  await user.type(screen.getByLabelText("Your email"), "njeri@shop.example.com");
  await user.type(screen.getByLabelText("Your mobile number"), "+254712345678");
  await user.type(screen.getByLabelText("Choose a password"), password);
  await user.type(screen.getByLabelText("Confirm password"), confirm);
}

describe("public signup", () => {
  it("offers only Standard and Premium and submits a trial signup", async () => {
    window.location.hash = "#/signup";
    const mock = mockFetch({
      "GET /api/v1/signup/plans": () => json(PLANS),
      "POST /api/v1/signup": () => json({ status: "pending", message: "ok" }, 201),
    });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);

    expect(await screen.findByText(/Standard/)).toBeInTheDocument();
    expect(screen.getByText(/Premium/)).toBeInTheDocument();
    expect(screen.getAllByRole("radio", { name: /Standard|Premium/ })).toHaveLength(2);
    expect(screen.getByText(/KES 2,500 \/ month/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Payment reference")).not.toBeInTheDocument();

    await fill(user);
    await user.click(screen.getByRole("radio", { name: /Premium/ }));
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("heading", { name: "Thank you" })).toBeInTheDocument();
    expect(mock.calls.find((c) => c.method === "POST")?.body).toEqual({
      business_name: "Mama Njeri Fashions",
      owner_name: "Njeri Wanjiru",
      owner_email: "njeri@shop.example.com",
      owner_phone: "+254712345678",
      password: "Abcdef",
      plan: "premium",
      mode: "trial",
      website: "",
    });
    expect(window.localStorage.length).toBe(0);
  });

  it("shows the payment instructions and asks for the reference when paying now", async () => {
    window.location.hash = "#/signup";
    const mock = mockFetch({
      "GET /api/v1/signup/plans": () => json(PLANS),
      "POST /api/v1/signup": () => json({ status: "pending", message: "ok" }, 201),
    });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    await fill(user);
    await user.click(screen.getByRole("radio", { name: /Pay now/ }));
    expect(screen.getByText("Pay to M-Pesa till 123456")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Payment reference"), "QWE123XYZ");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByRole("heading", { name: "Thank you" });
    const body = mock.calls.find((c) => c.method === "POST")?.body as Record<string, unknown>;
    expect(body.mode).toBe("paid");
    expect(body.payment_reference).toBe("QWE123XYZ");
  });

  it("does not call the server when the passwords differ, and shows the server's reason otherwise", async () => {
    window.location.hash = "#/signup";
    const mock = mockFetch({
      "GET /api/v1/signup/plans": () => json(PLANS),
      "POST /api/v1/signup": () => problem(409, "That email is already registered. Sign in instead.", "email_taken"),
    });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    await fill(user, "Abcdef", "Abcdeg");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(mock.calls.some((c) => c.method === "POST")).toBe(false);

    await user.clear(screen.getByLabelText("Confirm password"));
    await user.type(screen.getByLabelText("Confirm password"), "Abcdef");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already registered");
  });

  it("is reachable from the sign-in page", async () => {
    window.location.hash = "";
    const mock = mockFetch({});
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    expect(await screen.findByRole("link", { name: "Create a business account" })).toHaveAttribute("href", "#/signup");
  });
});

describe("a business that cannot operate yet", () => {
  const pendingSession = (billing: "trial" | "paid", reference = false) =>
    sessionPayload({
      keys: [],
      subscription: {
        status: "pending",
        restriction: "pending",
        plan: "premium",
        billing_mode: billing,
        payment_reference_on_file: reference,
        payment_confirmed: false,
        trial_ends_at: null,
        rejected_reason: null,
      },
    });

  async function signIn(user: ReturnType<typeof userEvent.setup>) {
    await user.type(await screen.findByLabelText("Email"), "owner@shop.example.com");
    await user.type(screen.getByLabelText("Password"), "Abcdef");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
  }

  it("shows a waiting screen instead of the app, with no navigation", async () => {
    window.location.hash = "#/overview";
    const mock = mockFetch({ "POST /api/v1/auth/login": () => json(pendingSession("trial")) });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    await signIn(user);
    expect(await screen.findByRole("heading", { name: "Waiting for approval" })).toBeInTheDocument();
    expect(screen.getByText(/Premium plan/)).toBeInTheDocument();
    expect(screen.getByText(/starts when we approve/)).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  it("lets a paying business add its payment reference", async () => {
    window.location.hash = "#/overview";
    const mock = mockFetch({
      "POST /api/v1/auth/login": () => json(pendingSession("paid")),
      "PUT /api/v1/business/subscription/payment-reference": () =>
        json({ status: "pending", restriction: "pending", plan: "premium", billing_mode: "paid", payment_reference_on_file: true, payment_confirmed: false, trial_ends_at: null, rejected_reason: null }),
    });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    await signIn(user);
    await user.type(await screen.findByLabelText("Payment reference"), "QWE123XYZ");
    await user.click(screen.getByRole("button", { name: "Save payment reference" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("we have your payment reference"));
    expect(mock.calls.find((c) => c.method === "PUT")?.body).toEqual({ payment_reference: "QWE123XYZ" });
  });

  it("explains an ended trial", async () => {
    window.location.hash = "#/overview";
    const ended = sessionPayload({
      subscription: {
        status: "active", restriction: "trial_expired", plan: "standard", billing_mode: "trial",
        payment_reference_on_file: false, payment_confirmed: false, trial_ends_at: "2026-12-16T08:00:00Z", rejected_reason: null,
      },
    });
    const mock = mockFetch({ "POST /api/v1/auth/login": () => json(ended) });
    const user = userEvent.setup();
    render(<App baseUrl={BASE} store={memoryStore()} fetchImpl={mock.fetch} />);
    await signIn(user);
    expect(await screen.findByRole("heading", { name: "Your free trial has ended" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Main" })).not.toBeInTheDocument();
  });
});
