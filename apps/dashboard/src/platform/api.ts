// Platform-admin API client. Completely separate from the tenant client: the admin access token lives
// in this closure only (never localStorage, sessionStorage, URLs or logs). A page reload signs the
// admin out, which is intended: tokens last ~20 minutes and there is no refresh.

import { ApiError, networkError, parseProblem } from "../api/errors";
import type { ServiceInfo } from "../api/types";

export type Scope = "setup" | "full";

export interface PlatformAdmin {
  id: string;
  email: string;
  name: string;
  mfa_enabled: boolean;
  must_change_password: boolean;
}

export interface AdminTokens {
  access_token: string;
  token_type: "Bearer";
  expires_in: number;
  scope: Scope;
  admin: PlatformAdmin;
}

export type LoginResult = AdminTokens | { mfa_required: true; mfa_token: string };

export type TenantStatus = "pending" | "active" | "suspended" | "rejected";
export type PlanKey = "standard" | "premium";

export interface TenantSummary {
  id: string;
  name: string;
  slug: string;
  status: TenantStatus;
  plan: PlanKey | null;
  billing_mode: "trial" | "paid" | null;
  restriction: "pending" | "trial_expired" | null;
  trial_ends_at: string | null;
  created_at: string;
  services: string[];
  owner_count: number;
  user_count: number;
}

export interface TenantUserRow {
  id: string;
  email: string;
  name: string;
  role: "owner" | "staff" | "read_only";
  status: "active" | "disabled";
  mfa_enabled: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  phone: string | null;
  invite_pending: boolean;
}

export type EmailStatus = "sent" | "not_configured" | "rejected" | "failed";

/** A one-time sign-up link. Shown once; the server keeps only its hash. */
export interface Invite {
  url: string;
  expires_at: string | null;
  email_status: EmailStatus;
  message: string;
}

export interface TenantDetail {
  id: string;
  name: string;
  slug: string;
  status: TenantStatus;
  plan: PlanKey | null;
  billing_mode: "trial" | "paid" | null;
  payment_reference: string | null;
  payment_confirmed_at: string | null;
  trial_ends_at: string | null;
  approved_at: string | null;
  rejected_reason: string | null;
  restriction: "pending" | "trial_expired" | null;
  currency: string;
  default_language: string;
  contact_phone: string | null;
  contact_email: string | null;
  created_at: string;
  services: string[];
  users: TenantUserRow[];
}

export interface NewTenant {
  name: string;
  slug: string;
  services: string[];
  owner_email: string;
  owner_name: string;
  owner_phone?: string;
  contact_phone?: string;
  contact_email?: string;
}

export interface AuditItem {
  id: string;
  created_at: string;
  tenant_id: string | null;
  tenant_name: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  actor: string | null;
  after: Record<string, unknown> | null;
}

export interface PlatformClientOptions {
  baseUrl: string;
  fetchImpl?: typeof fetch;
  /** The server rejected the token (expired or invalid): the admin must sign in again. */
  onUnauthorized(): void;
  /** A full-scope action was attempted with a setup-scope token. */
  onSetupRequired(): void;
}

const ROOT = "/api/v1/platform";

export class PlatformClient {
  private token: string | null = null;
  private readonly fetchImpl: typeof fetch;

  constructor(private readonly options: PlatformClientOptions) {
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
  }

  setToken(token: string | null): void {
    this.token = token;
  }

  private async send<T>(method: string, path: string, body?: unknown, auth = true): Promise<T> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth && this.token) headers.Authorization = `Bearer ${this.token}`;
    let response: Response;
    try {
      response = await this.fetchImpl(`${this.options.baseUrl}${ROOT}${path}`, {
        method,
        headers,
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
        cache: "no-store",
        credentials: "omit",
      });
    } catch {
      throw networkError();
    }
    if (!response.ok) {
      const error = await parseProblem(response);
      if (auth && error.status === 401) this.options.onUnauthorized();
      if (error.status === 403 && error.code === "setup_required") this.options.onSetupRequired();
      throw error;
    }
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  // ---- auth ----
  login(email: string, password: string) {
    return this.send<LoginResult>("POST", "/auth/login", { email, password }, false);
  }
  verifyMfa(mfaToken: string, code: string) {
    return this.send<AdminTokens>("POST", "/auth/mfa/verify", { mfa_token: mfaToken, code }, false);
  }
  me() {
    return this.send<{ admin: PlatformAdmin; scope: Scope }>("GET", "/auth/me");
  }
  changePassword(current: string, next: string) {
    return this.send<AdminTokens>("POST", "/auth/change-password", { current_password: current, new_password: next });
  }
  mfaSetup() {
    return this.send<{ secret: string; otpauth_uri: string }>("POST", "/auth/mfa/setup");
  }
  mfaEnable(code: string) {
    return this.send<{ mfa_enabled: true; reauth_required: boolean }>("POST", "/auth/mfa/enable", { code });
  }

  // ---- businesses ----
  services() {
    return this.send<ServiceInfo[]>("GET", "/services");
  }
  tenants(q: string, status?: TenantStatus) {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (status) params.set("status", status);
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.send<{ items: TenantSummary[] }>("GET", `/tenants${query}`);
  }
  approve(id: string) {
    return this.send<TenantDetail>("POST", `/tenants/${encodeURIComponent(id)}/approve`);
  }
  reject(id: string, reason: string) {
    return this.send<TenantDetail>("POST", `/tenants/${encodeURIComponent(id)}/reject`, reason ? { reason } : {});
  }
  confirmPayment(id: string, paymentReference: string) {
    return this.send<TenantDetail>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/confirm-payment`,
      paymentReference ? { payment_reference: paymentReference } : {},
    );
  }
  createTenant(input: NewTenant) {
    return this.send<{
      tenant: TenantSummary;
      owner: { id: string; email: string; name: string; phone: string | null };
      invite: Invite;
    }>("POST", "/tenants", input);
  }
  tenant(id: string) {
    return this.send<TenantDetail>("GET", `/tenants/${encodeURIComponent(id)}`);
  }
  setServices(id: string, keys: string[]) {
    return this.send<TenantDetail>("PUT", `/tenants/${encodeURIComponent(id)}/services`, { services: keys });
  }
  setStatus(id: string, status: "active" | "suspended") {
    return this.send<TenantDetail>("POST", `/tenants/${encodeURIComponent(id)}/status`, { status });
  }
  addOwner(id: string, input: { email: string; name: string; phone?: string }) {
    return this.send<{ user: TenantUserRow; invite: Invite }>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/owners`,
      input,
    );
  }
  resendInvite(id: string, userId: string) {
    return this.send<{ invite: Invite }>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/users/${encodeURIComponent(userId)}/invite`,
    );
  }
  resetPassword(id: string, userId: string) {
    return this.send<{ temporary_password: string }>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/users/${encodeURIComponent(userId)}/reset-password`,
    );
  }
  resetMfa(id: string, userId: string) {
    return this.send<{ mfa_enabled: false }>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/users/${encodeURIComponent(userId)}/reset-mfa`,
    );
  }
  setUserStatus(id: string, userId: string, status: "active" | "disabled") {
    return this.send<TenantUserRow>(
      "POST",
      `/tenants/${encodeURIComponent(id)}/users/${encodeURIComponent(userId)}/status`,
      { status },
    );
  }
  audit(tenantId: string) {
    const query = new URLSearchParams({ limit: "100" });
    if (tenantId) query.set("tenant_id", tenantId);
    return this.send<{ items: AuditItem[] }>("GET", `/audit?${query.toString()}`);
  }
}

export function isApiError(error: unknown, code: string): boolean {
  return error instanceof ApiError && error.code === code;
}
