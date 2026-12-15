/**
 * Drives the console's real PlatformClient against a REAL running API. Skipped unless REAL_API_URL is set, so
 * it never runs in CI. It creates data in whatever database the API points at: use a scratch database only.
 *
 *   REAL_API_URL=http://localhost:8000 REAL_PLATFORM_EMAIL=... REAL_PLATFORM_TEMP=... \
 *   REAL_NEW_PASSWORD='<a long scratch password>' npx vitest run platform-real-api
 *
 * REAL_PLATFORM_TEMP is the temporary password printed by `python -m app.cli create-platform-admin`.
 */
import { describe, expect, it } from "vitest";
import { ApiError } from "../api/errors";
import { PlatformClient } from "../platform/api";

const env = (globalThis as unknown as { process: { env: Record<string, string | undefined> } }).process.env;
const BASE = env.REAL_API_URL ?? "";
const EMAIL = env.REAL_PLATFORM_EMAIL ?? "";
const TEMP = env.REAL_PLATFORM_TEMP ?? "";
const NEW_PASSWORD = env.REAL_NEW_PASSWORD ?? "";

/** RFC 6238 code for a base32 secret, the way an authenticator app computes it (Web Crypto, no Node types). */
async function totp(secret: string, offsetSteps = 0): Promise<string> {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = new Uint8Array((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const counter = Math.floor(Date.now() / 30000) + offsetSteps;
  const msg = new DataView(new ArrayBuffer(8));
  msg.setUint32(0, Math.floor(counter / 2 ** 32));
  msg.setUint32(4, counter >>> 0);
  const cryptoKey = await crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-1" }, false, ["sign"]);
  const h = new Uint8Array(await crypto.subtle.sign("HMAC", cryptoKey, msg));
  const o = h[h.length - 1] & 0xf;
  const n = ((h[o] & 0x7f) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3];
  return String(n % 1_000_000).padStart(6, "0");
}

function client() {
  return new PlatformClient({ baseUrl: BASE, onUnauthorized() {}, onSetupRequired() {} });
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

describe.skipIf(!BASE)("platform console against a real API", () => {
  it("runs the whole console flow", async () => {
    const suffix = Date.now().toString(36);
    const api = client();

    // first sign-in: setup scope only
    const first = await api.login(EMAIL, TEMP);
    if ("mfa_required" in first) throw new Error("fresh admin should not have two-step verification yet");
    expect(first.scope).toBe("setup");
    expect(first.admin.must_change_password).toBe(true);
    api.setToken(first.access_token);
    expect((await rejection(api.tenants(""))).code).toBe("setup_required");

    // password, then two-step verification
    const changed = await api.changePassword(TEMP, NEW_PASSWORD);
    expect(changed.scope).toBe("setup");
    api.setToken(changed.access_token);
    const { secret, otpauth_uri } = await api.mfaSetup();
    expect(otpauth_uri.startsWith("otpauth://totp/")).toBe(true);
    expect((await rejection(api.mfaEnable("000000"))).code).toBe("invalid_code");
    expect(await api.mfaEnable(await totp(secret))).toEqual({ mfa_enabled: true, reauth_required: true });
    expect((await rejection(api.tenants(""))).code).toBe("setup_required");

    // full sign-in needs the second factor (the next step's code, since this step's was just used)
    const again = await client().login(EMAIL, NEW_PASSWORD);
    if (!("mfa_required" in again)) throw new Error("expected the second step");
    const full = await client().verifyMfa(again.mfa_token, await totp(secret, 1));
    expect(full.scope).toBe("full");
    api.setToken(full.access_token);
    expect((await api.me()).scope).toBe("full");

    // businesses
    const services = await api.services();
    expect(services.find((s) => s.key === "catalogue")?.available).toBe(true);
    const slug = `smoke-${suffix}`;
    const created = await api.createTenant({
      name: `Smoke ${suffix}`,
      slug,
      services: ["catalogue", "whatsapp_ai", "orders"],
      owner_email: `owner-${suffix}@example.com`,
      owner_name: "Smoke Owner",
    });
    expect(created.invite.url).toContain("/#/invite/");
    expect("temporary_password" in created.owner).toBe(false);
    expect(created.tenant.services).toEqual(["catalogue", "orders", "whatsapp_ai"]);
    expect((await rejection(api.createTenant({ ...{
      name: "Dup", slug, services: [], owner_email: `x-${suffix}@example.com`, owner_name: "X" } }))).code).toBe("slug_taken");

    const id = created.tenant.id;
    expect((await api.tenants(suffix)).items.map((t) => t.slug)).toEqual([slug]);
    const detail = await api.tenant(id);
    expect(detail.users).toHaveLength(1);
    expect(detail.users[0].role).toBe("owner");

    expect((await api.setServices(id, ["orders"])).services).toEqual(["orders"]);
    const owner2 = await api.addOwner(id, { email: `second-${suffix}@example.com`, name: "Second Owner" });
    expect(owner2.user.role).toBe("owner");
    const reset = await api.resetPassword(id, owner2.user.id);
    expect(reset.temporary_password.length).toBeGreaterThanOrEqual(16);
    expect(await api.resetMfa(id, owner2.user.id)).toEqual({ mfa_enabled: false });
    expect((await api.setUserStatus(id, owner2.user.id, "disabled")).status).toBe("disabled");
    expect((await api.setStatus(id, "suspended")).status).toBe("suspended");
    expect((await api.setStatus(id, "active")).status).toBe("active");

    // the tenant API agrees with what the console did
    const OWNER_PW = "Smoke" + suffix + "A";
    const accepted = await fetch(`${BASE}/api/v1/auth/invite/accept`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: created.invite.url.split("/").pop(), new_password: OWNER_PW }),
    });
    expect(accepted.status).toBe(204);
    const tenantLogin = await fetch(`${BASE}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: `owner-${suffix}@example.com`, password: OWNER_PW }),
    });
    expect(tenantLogin.status).toBe(200);
    const profile = await tenantLogin.json();
    expect(profile.services.map((s: { key: string }) => s.key)).toEqual(["orders"]);

    // audit shows what happened, attributed to this administrator
    const audit = await api.audit(id);
    const actions = audit.items.map((i) => i.action);
    expect(actions).toEqual(expect.arrayContaining(["platform.create_tenant", "platform.set_services"]));
    expect(new Set(audit.items.map((i) => i.actor))).toEqual(new Set([EMAIL.toLowerCase()]));
    expect(JSON.stringify(audit)).not.toContain(created.invite.url.split("/").pop()!);
  });
});
