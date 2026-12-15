import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import App from "../App";
import type { Role } from "../api/types";
import { BASE, json, memoryStore, mockFetch, problem, sessionPayload } from "./helpers";

const NOW = Date.now();
const iso = (hoursAgo: number) => new Date(NOW - hoursAgo * 3_600_000).toISOString();

function conversation(overrides: Record<string, unknown> = {}) {
  return {
    id: "c1", status: "bot", assigned_user_id: null, last_message_at: iso(1), last_customer_message_at: iso(1),
    customer: { id: "cu1", name: "Jane Wanjiru", phone: "+254711000001", language: "en", opted_out: false },
    preview: "hi", ...overrides,
  };
}

const MESSAGES = {
  items: [ // the API returns newest first
    { id: "m3", direction: "out", sender: "bot", type: "text", body: "Welcome to Shop. Reply with a number", status: "sent", error_code: null, created_at: iso(0.9) },
    { id: "m2", direction: "in", sender: "customer", type: "text", body: "hello there", status: "received", error_code: null, created_at: iso(1) },
  ],
  next_cursor: null,
};

function setup(role: Role, opts: { conv?: Record<string, unknown>; extra?: Record<string, () => Response> } = {}) {
  window.location.hash = "/conversations/c1";
  const mock = mockFetch({
    "POST /api/v1/auth/refresh": () => json(sessionPayload({ role })),
    "GET /api/v1/conversations/c1": () => json(conversation(opts.conv)),
    "GET /api/v1/conversations/c1/messages": () => json(MESSAGES),
    "GET /api/v1/conversations": () => json({ items: [conversation()], next_cursor: null }),
    ...opts.extra,
  });
  render(<App baseUrl={BASE} store={memoryStore("stored")} fetchImpl={mock.fetch} />);
  return mock;
}

describe("conversation screen", () => {
  it("shows messages oldest first with who sent them and their delivery state", async () => {
    setup("staff");
    const thread = await screen.findByRole("list", { name: "Messages" });
    await waitFor(() => expect(within(thread).getAllByRole("listitem")).toHaveLength(2));
    const bubbles = within(thread).getAllByRole("listitem").map((li) => li.textContent ?? "");
    expect(bubbles[0]).toContain("hello there");
    expect(bubbles[1]).toContain("Welcome to Shop");
    expect(bubbles[0]).toContain("Customer");
    expect(bubbles[1]).toContain("Assistant");
    expect(bubbles[1]).toContain("sent");
  });

  it("staff can take over and reply; the reply is sent as text", async () => {
    const mock = setup("staff", {
      extra: {
        "POST /api/v1/conversations/c1/handover": () => json(conversation({ status: "handover" })),
        "POST /api/v1/conversations/c1/messages": () => json({ id: "m9", status: "queued" }, 201),
      },
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Take over this chat" }));
    await screen.findByRole("button", { name: "Hand back to assistant" });
    await user.type(screen.getByLabelText("Reply as your team"), "Hi Jane, Sheila here");
    await user.click(screen.getByRole("button", { name: "Send reply" }));
    await waitFor(() => expect(mock.count("POST /api/v1/conversations/c1/messages")).toBe(1));
    const sent = mock.calls.find((c) => c.method === "POST" && c.path.endsWith("/messages"));
    expect(sent?.body).toEqual({ body: "Hi Jane, Sheila here" });
  });

  it("read-only users can read but get no take-over or reply controls", async () => {
    setup("read_only");
    await screen.findByRole("list", { name: "Messages" });
    expect(screen.queryByRole("button", { name: "Take over this chat" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Reply as your team")).not.toBeInTheDocument();
  });

  it("explains and blocks replying once the 24-hour window has closed", async () => {
    setup("staff", { conv: { last_customer_message_at: iso(30) } });
    expect(await screen.findByText(/24-hour reply window has closed/)).toBeInTheDocument();
    await userEvent.setup().type(screen.getByLabelText("Reply as your team"), "late");
    expect(screen.getByRole("button", { name: "Send reply" })).toBeDisabled();
  });

  it("shows the server's reason when a send is refused", async () => {
    setup("staff", {
      extra: {
        "POST /api/v1/conversations/c1/messages": () =>
          problem(409, "This customer has opted out of messages.", "customer_opted_out"),
      },
    });
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Reply as your team"), "hello");
    await user.click(screen.getByRole("button", { name: "Send reply" }));
    expect(await screen.findByText("This customer has opted out of messages.")).toBeInTheDocument();
  });
});

describe("whatsapp number screen", () => {
  function whatsapp(role: Role, account: Record<string, unknown>) {
    window.location.hash = "/whatsapp";
    const mock = mockFetch({
      "POST /api/v1/auth/refresh": () => json(sessionPayload({ role })),
      "GET /api/v1/business/whatsapp-account": () => json(account),
      "PUT /api/v1/business/whatsapp-account": () => json({ connected: true, token_hint: "…1234" }),
    });
    render(<App baseUrl={BASE} store={memoryStore("stored")} fetchImpl={mock.fetch} />);
    return mock;
  }

  it("never displays the access token, only a hint, and warns while in test mode", async () => {
    whatsapp("owner", { connected: true, status: "active", phone_number_id: "123456", display_number: "+254700000001", token_hint: "…1234", send_mode: "dry_run" });
    expect(await screen.findByText(/…1234/)).toBeInTheDocument();
    expect(screen.getByText(/not sent/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Replace connection" })).toBeInTheDocument();
  });

  it("only the owner can connect; staff see the status without controls", async () => {
    whatsapp("staff", { connected: false });
    expect(await screen.findByText("No number connected")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect number" })).not.toBeInTheDocument();
  });

  it("the owner connects a number and the token is sent once, as a password field", async () => {
    const mock = whatsapp("owner", { connected: false });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Connect number" }));
    const token = screen.getByLabelText("Access token");
    expect(token).toHaveAttribute("type", "password");
    await user.type(screen.getByLabelText("Phone number ID"), "100000000000001");
    await user.type(token, "EAAG-token-0123456789-abcdefghij");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Connect number" }));
    await waitFor(() => expect(mock.count("PUT /api/v1/business/whatsapp-account")).toBe(1));
    const put = mock.calls.find((c) => c.method === "PUT");
    expect(put?.body).toMatchObject({ phone_number_id: "100000000000001", access_token: "EAAG-token-0123456789-abcdefghij" });
  });
});
