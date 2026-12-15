import type { TokenStore } from "../api/client";
import type { AuthSuccess, Role, ServiceInfo, ServiceKey } from "../api/types";

export const BASE = "https://api.test";

export function memoryStore(initial: string | null = null): TokenStore & { value: string | null } {
  const store = {
    value: initial,
    get() {
      return store.value;
    },
    set(token: string | null) {
      store.value = token;
    },
  };
  return store;
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": status >= 400 ? "application/problem+json" : "application/json", ...headers },
  });
}

export function problem(status: number, detail: string, code?: string, extra: Record<string, unknown> = {}): Response {
  return json({ title: "Error", status, detail, code, request_id: "req-1234567890", ...extra }, status);
}

export interface Call {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
  url: string;
}

export type Handler = (call: Call) => Response | Promise<Response>;

/** A fetch stand-in routed by "METHOD /path". Records every call. */
export function mockFetch(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const impl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const parsed = new URL(url);
    const method = (init?.method ?? "GET").toUpperCase();
    const call: Call = {
      method,
      path: parsed.pathname,
      url,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    };
    calls.push(call);
    const handler = routes[`${method} ${parsed.pathname}`];
    if (!handler) return problem(404, `no mock for ${method} ${parsed.pathname}`);
    return handler(call);
  }) as typeof fetch;
  return { fetch: impl, calls, count: (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key).length };
}

const SERVICE_LABEL: Record<string, string> = {
  catalogue: "Catalogue and inventory",
  whatsapp_ai: "WhatsApp AI assistant",
  orders: "Orders and fulfilment",
};

export function services(...keys: ServiceKey[]): ServiceInfo[] {
  return keys.map((key) => ({ key, label: SERVICE_LABEL[key] ?? key, description: `${key} description`, available: true }));
}

export function sessionPayload(
  overrides: Partial<{
    role: Role;
    keys: ServiceKey[];
    mustChange: boolean;
    refresh: string;
    access: string;
    mfa: boolean;
    tenantName: string;
    subscription: NonNullable<AuthSuccess["subscription"]>;
  }> = {},
): AuthSuccess {
  const { role = "owner", keys = ["catalogue", "whatsapp_ai", "orders"], mustChange = false } = overrides;
  return {
    access_token: overrides.access ?? "access-1",
    refresh_token: overrides.refresh ?? "refresh-2",
    token_type: "Bearer",
    expires_in: 900,
    user: { id: "u1", email: "owner@shop.example.com", name: "Njeri", mfa_enabled: overrides.mfa ?? false },
    tenant: { id: "t1", name: overrides.tenantName ?? "Mama Njeri Fashions", slug: "mama-njeri", currency: "KES", default_language: "en" },
    role,
    must_change_password: mustChange,
    services: services(...keys),
    ...(overrides.subscription ? { subscription: overrides.subscription } : {}),
  };
}
