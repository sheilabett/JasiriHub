import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { ApiError } from "../api/errors";
import { createLocalTokenStore } from "../auth/storage";
import { BASE, json, memoryStore, mockFetch, problem, sessionPayload } from "./helpers";

const REFRESH = "POST /api/v1/auth/refresh";

describe("ApiClient refresh behaviour", () => {
  it("shares ONE refresh between concurrent 401s, retries each request once, and stores the rotated token", async () => {
    const store = memoryStore("refresh-old");
    let refreshed = false;
    const mock = mockFetch({
      "GET /api/v1/a": (c) => (c.headers.Authorization === "Bearer access-new" ? json({ ok: "a" }) : problem(401, "expired", "invalid_token")),
      "GET /api/v1/b": (c) => (c.headers.Authorization === "Bearer access-new" ? json({ ok: "b" }) : problem(401, "expired", "invalid_token")),
      [REFRESH]: async () => {
        refreshed = true;
        await new Promise((r) => setTimeout(r, 20));
        return json(sessionPayload({ access: "access-new", refresh: "refresh-new" }));
      },
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    const [a, b] = await Promise.all([client.request("GET", "/api/v1/a"), client.request("GET", "/api/v1/b")]);

    expect(a).toEqual({ ok: "a" });
    expect(b).toEqual({ ok: "b" });
    expect(refreshed).toBe(true);
    expect(mock.count(REFRESH)).toBe(1); // single flight: a second refresh would look like token theft
    expect(mock.count("GET /api/v1/a")).toBe(2); // original + exactly one retry
    expect(mock.count("GET /api/v1/b")).toBe(2);
    expect(store.value).toBe("refresh-new");
  });

  it("retries a request only once: a second 401 is surfaced, not looped", async () => {
    const store = memoryStore("r1");
    const mock = mockFetch({
      "GET /api/v1/x": () => problem(401, "nope", "invalid_token"),
      [REFRESH]: () => json(sessionPayload({ refresh: "r2" })),
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    await expect(client.request("GET", "/api/v1/x")).rejects.toMatchObject({ status: 401 });
    expect(mock.count("GET /api/v1/x")).toBe(2);
    expect(mock.count(REFRESH)).toBe(1);
  });

  it("signs out when the refresh token is rejected: clears storage, notifies, and fails the request", async () => {
    const store = memoryStore("r-bad");
    const onSignedOut = vi.fn();
    const mock = mockFetch({
      "GET /api/v1/x": () => problem(401, "expired", "invalid_token"),
      [REFRESH]: () => problem(401, "Please sign in again.", "invalid_token"),
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch, onSignedOut });

    const error = await client.request("GET", "/api/v1/x").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("session_ended");
    expect(store.value).toBeNull();
    expect(onSignedOut).toHaveBeenCalledTimes(1);
  });

  it("does not sign the user out on a network failure or throttling during refresh", async () => {
    const store = memoryStore("r1");
    const onSignedOut = vi.fn();
    const mock = mockFetch({
      "GET /api/v1/x": () => problem(401, "expired", "invalid_token"),
      [REFRESH]: () => problem(429, "Too many attempts.", "rate_limited", {}),
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch, onSignedOut });

    await expect(client.request("GET", "/api/v1/x")).rejects.toMatchObject({ status: 429 });
    expect(store.value).toBe("r1");
    expect(onSignedOut).not.toHaveBeenCalled();

    const offline = new ApiClient({
      baseUrl: BASE,
      store,
      fetchImpl: (() => Promise.reject(new TypeError("offline"))) as typeof fetch,
      onSignedOut,
    });
    await expect(offline.restore()).rejects.toMatchObject({ code: "network_error" });
    expect(store.value).toBe("r1");
    expect(onSignedOut).not.toHaveBeenCalled();
  });

  it("falls back to a token another tab already rotated instead of signing out", async () => {
    const store = memoryStore("r-tab-a");
    const seen: string[] = [];
    const mock = mockFetch({
      [REFRESH]: (c) => {
        const sent = (c.body as { refresh_token: string }).refresh_token;
        seen.push(sent);
        if (sent === "r-tab-a") {
          store.set("r-tab-b"); // the other tab won the race and stored the rotated token
          return problem(401, "Please sign in again.", "invalid_token");
        }
        return json(sessionPayload({ refresh: "r-final" }));
      },
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    const session = await client.restore();

    expect(session).not.toBeNull();
    expect(seen).toEqual(["r-tab-a", "r-tab-b"]);
    expect(store.value).toBe("r-final");
  });
});

describe("refresh-token rotation", () => {
  it("restore() persists the NEW refresh token and the next refresh uses it", async () => {
    const store = memoryStore("r1");
    const sent: string[] = [];
    let n = 1;
    const mock = mockFetch({
      [REFRESH]: (c) => {
        sent.push((c.body as { refresh_token: string }).refresh_token);
        n += 1;
        return json(sessionPayload({ refresh: `r${n}`, access: `a${n}` }));
      },
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    await client.restore();
    expect(store.value).toBe("r2");
    await client.restore();
    expect(store.value).toBe("r3");
    expect(sent).toEqual(["r1", "r2"]); // never re-sends a rotated-out token
  });

  it("returns null without any request when there is no stored session", async () => {
    const mock = mockFetch({});
    const client = new ApiClient({ baseUrl: BASE, store: memoryStore(null), fetchImpl: mock.fetch });
    expect(await client.restore()).toBeNull();
    expect(mock.calls).toHaveLength(0);
  });
});

describe("token handling", () => {
  it("keeps the access token out of storage and URLs; only the refresh token is persisted", async () => {
    const store = createLocalTokenStore();
    const mock = mockFetch({
      "GET /api/v1/things": () => json({ ok: true }),
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });
    client.adopt(sessionPayload({ access: "SECRET-ACCESS-TOKEN", refresh: "SECRET-REFRESH-TOKEN" }));

    await client.request("GET", "/api/v1/things", { query: { q: "shirt" } });

    const entries: string[] = [];
    for (let i = 0; i < window.localStorage.length; i += 1) {
      const key = window.localStorage.key(i) ?? "";
      entries.push(`${key}=${window.localStorage.getItem(key) ?? ""}`);
    }
    const stored = entries.join("\n");
    expect(stored).toContain("SECRET-REFRESH-TOKEN");
    expect(stored).not.toContain("SECRET-ACCESS-TOKEN");
    expect(mock.calls[0]?.headers.Authorization).toBe("Bearer SECRET-ACCESS-TOKEN");
    for (const call of mock.calls) {
      expect(call.url).not.toContain("SECRET");
    }
    expect(mock.calls[0]?.url).toBe(`${BASE}/api/v1/things?q=shirt`);
  });

  it("logout forgets tokens locally first, then revokes the server session best-effort", async () => {
    const store = memoryStore("r-live");
    const mock = mockFetch({ "POST /api/v1/auth/logout": () => json(null, 204) });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    await client.logout();

    expect(store.value).toBeNull();
    expect(mock.calls[0]?.body).toEqual({ refresh_token: "r-live" });
    expect(mock.calls[0]?.headers.Authorization).toBeUndefined();

    const failing = new ApiClient({ baseUrl: BASE, store: memoryStore("x"), fetchImpl: (() => Promise.reject(new Error("down"))) as typeof fetch });
    await expect(failing.logout()).resolves.toBeUndefined();
  });

  it("does not try to refresh for calls that are not authenticated (sign-in failures stay 401)", async () => {
    const store = memoryStore("r1");
    const mock = mockFetch({
      "POST /api/v1/auth/login": () => problem(401, "Invalid email or password.", "invalid_credentials"),
    });
    const client = new ApiClient({ baseUrl: BASE, store, fetchImpl: mock.fetch });

    await expect(client.request("POST", "/api/v1/auth/login", { body: {}, auth: false })).rejects.toMatchObject({
      status: 401,
      code: "invalid_credentials",
    });
    expect(mock.count(REFRESH)).toBe(0);
  });
});
