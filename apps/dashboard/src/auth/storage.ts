import type { TokenStore } from "../api/client";

const KEY = "jasirihub.refresh";

/** localStorage-backed refresh-token store. Storage can be missing or throw (private windows, blocked
 * site data), so every access is guarded and the app still works for the current tab without it. */
export function createLocalTokenStore(): TokenStore {
  let memory: string | null = null;
  return {
    get() {
      try {
        return window.localStorage.getItem(KEY) ?? memory;
      } catch {
        return memory;
      }
    },
    set(token) {
      memory = token;
      try {
        if (token === null) window.localStorage.removeItem(KEY);
        else window.localStorage.setItem(KEY, token);
      } catch {
        /* storage unavailable: keep the token in memory for this tab only */
      }
    },
  };
}
