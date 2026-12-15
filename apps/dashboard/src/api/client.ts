import { ApiError, networkError, parseProblem } from "./errors";
import type { AuthSuccess } from "./types";

/** Where the long-lived refresh token is kept (localStorage in the app, a stub in tests). */
export interface TokenStore {
  get(): string | null;
  set(token: string | null): void;
}

export interface ClientOptions {
  baseUrl: string;
  store: TokenStore;
  fetchImpl?: typeof fetch;
  /** Called when a background refresh returns a fresh session (profile may have changed). */
  onSession?: (session: AuthSuccess) => void;
  /** Called when the server definitively rejected the refresh token: the user must sign in again. */
  onSignedOut?: () => void;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export interface RequestOptions {
  body?: unknown;
  query?: Query;
  /** Defaults to true. Sign-in, refresh and logout calls pass false. */
  auth?: boolean;
}

const SESSION_ENDED = "Your session has ended. Please sign in again.";

export class ApiClient {
  /** The 15-minute access token lives in memory only: never in storage, URLs or logs. */
  private accessToken: string | null = null;
  private refreshing: Promise<AuthSuccess | null> | null = null;
  private readonly fetchImpl: typeof fetch;

  constructor(private readonly options: ClientOptions) {
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
  }

  get baseUrl(): string {
    return this.options.baseUrl;
  }

  /** Take ownership of a fresh session: keep the access token in memory, persist the NEW refresh token. */
  adopt(session: AuthSuccess): void {
    this.accessToken = session.access_token;
    this.options.store.set(session.refresh_token);
  }

  clear(): void {
    this.accessToken = null;
    this.options.store.set(null);
  }

  hasStoredSession(): boolean {
    return this.options.store.get() !== null;
  }

  /** Restore a session on page load from the stored refresh token. Null if there is none or it was rejected. */
  async restore(): Promise<AuthSuccess | null> {
    if (!this.options.store.get()) return null;
    return this.refreshOnce();
  }

  /** Revoke the server session (best effort) and forget everything locally. */
  async logout(): Promise<void> {
    const token = this.options.store.get();
    this.clear();
    if (!token) return;
    try {
      await this.send("POST", "/api/v1/auth/logout", { body: { refresh_token: token }, auth: false });
    } catch {
      /* already signed out locally; the server session expires on its own */
    }
  }

  async request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const auth = options.auth !== false;
    let response = await this.send(method, path, options);

    if (response.status === 401 && auth && this.options.store.get()) {
      const session = await this.refreshOnce();
      if (session === null) throw new ApiError({ status: 401, code: "session_ended", message: SESSION_ENDED });
      response = await this.send(method, path, options); // retried exactly once
    }

    if (!response.ok) throw await parseProblem(response);
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  }

  /** Concurrent callers share one refresh call: the server rotates tokens, so a second call would look like theft. */
  private refreshOnce(): Promise<AuthSuccess | null> {
    if (this.refreshing === null) {
      this.refreshing = this.doRefresh().finally(() => {
        this.refreshing = null;
      });
    }
    return this.refreshing;
  }

  private async doRefresh(retryWithStoredToken = true): Promise<AuthSuccess | null> {
    const token = this.options.store.get();
    if (!token) return null;

    let response: Response;
    try {
      response = await this.send("POST", "/api/v1/auth/refresh", { body: { refresh_token: token }, auth: false });
    } catch (error) {
      throw error instanceof ApiError ? error : networkError();
    }

    if (response.ok) {
      const session = (await response.json()) as AuthSuccess;
      this.adopt(session); // always persist the rotated refresh token
      this.options.onSession?.(session);
      return session;
    }

    if (response.status === 401 || response.status === 403) {
      // Another tab may have rotated the token a moment ago: if storage now holds a different one, try that once.
      const current = this.options.store.get();
      if (retryWithStoredToken && current && current !== token) return this.doRefresh(false);
      this.clear();
      this.options.onSignedOut?.();
      return null;
    }
    // Throttled or server trouble: keep the tokens and report the problem.
    throw await parseProblem(response);
  }

  private async send(method: string, path: string, options: RequestOptions): Promise<Response> {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (options.body !== undefined) headers["Content-Type"] = "application/json";
    if (options.auth !== false && this.accessToken) headers.Authorization = `Bearer ${this.accessToken}`;
    try {
      return await this.fetchImpl(this.url(path, options.query), {
        method,
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
      });
    } catch {
      throw networkError();
    }
  }

  private url(path: string, query?: Query): string {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query ?? {})) {
      if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
    }
    const qs = params.toString();
    return `${this.options.baseUrl}${path}${qs ? `?${qs}` : ""}`;
  }
}
