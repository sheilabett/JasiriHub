import { createContext, useContext } from "react";
import type { PlatformAdmin, PlatformClient } from "./api";

export interface PlatformSession {
  api: PlatformClient;
  admin: PlatformAdmin;
  /** Discards the in-memory token. There is no server session to revoke. */
  signOut(): void;
}

export const PlatformContext = createContext<PlatformSession | null>(null);

export function usePlatform(): PlatformSession {
  const value = useContext(PlatformContext);
  if (!value) throw new Error("usePlatform must be used inside the platform console");
  return value;
}
