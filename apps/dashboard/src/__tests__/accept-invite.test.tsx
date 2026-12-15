import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { inviteTokenFromPath } from "../pages/AcceptInvite";

const TOKEN = "t".repeat(43);

function open(fetchImpl: typeof fetch) {
  window.location.hash = `#/invite/${TOKEN}`;
  return render(<App baseUrl="https://api.test" fetchImpl={fetchImpl} />);
}

describe("owner invitation page", () => {
  it("recognises only well-formed invitation paths", () => {
    expect(inviteTokenFromPath(`invite/${TOKEN}`)).toBe(TOKEN);
    expect(inviteTokenFromPath("invite/short")).toBeNull();
    expect(inviteTokenFromPath(`platform/invite/${TOKEN}`)).toBeNull();
    expect(inviteTokenFromPath("")).toBeNull();
  });

  it("sets the password with the token, then points to sign-in", async () => {
    const fetchImpl = vi.fn(async () => new Response(null, { status: 204 })) as unknown as typeof fetch;
    const user = userEvent.setup();
    open(fetchImpl);
    expect(await screen.findByRole("heading", { name: "Welcome to JasiriHub" })).toBeInTheDocument();
    expect(screen.getByText("At least 6 characters")).toBeInTheDocument();
    expect(screen.getByText("At least one capital letter")).toBeInTheDocument();
    await user.type(screen.getByLabelText("New password"), "Abcdef");
    await user.type(screen.getByLabelText("Confirm new password"), "Abcdef");
    await user.click(screen.getByRole("button", { name: "Save password" }));
    expect(await screen.findByRole("heading", { name: "Password saved" })).toBeInTheDocument();
    const [url, init] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0]!;
    expect(url).toBe("https://api.test/api/v1/auth/invite/accept");
    expect(JSON.parse((init as RequestInit).body as string)).toEqual({ token: TOKEN, new_password: "Abcdef" });
    expect(window.localStorage.length).toBe(0);
  });

  it("does not call the server when the two passwords differ", async () => {
    const fetchImpl = vi.fn() as unknown as typeof fetch;
    const user = userEvent.setup();
    open(fetchImpl);
    await user.type(await screen.findByLabelText("New password"), "Abcdef");
    await user.type(screen.getByLabelText("Confirm new password"), "Abcdeg");
    await user.click(screen.getByRole("button", { name: "Save password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("shows the server's reason when the link is expired", async () => {
    const fetchImpl = vi.fn(
      async () =>
        new Response(JSON.stringify({ detail: "This invitation link is not valid or has expired. Ask for a new one.", code: "invalid_invite" }), {
          status: 400,
          headers: { "Content-Type": "application/problem+json" },
        }),
    ) as unknown as typeof fetch;
    const user = userEvent.setup();
    open(fetchImpl);
    await user.type(await screen.findByLabelText("New password"), "Abcdef");
    await user.type(screen.getByLabelText("Confirm new password"), "Abcdef");
    await user.click(screen.getByRole("button", { name: "Save password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("has expired");
  });
});
