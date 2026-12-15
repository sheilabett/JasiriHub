export const config = {
  /** API origin without a trailing slash. Empty means the dashboard has not been connected to an API. */
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, ""),
};
