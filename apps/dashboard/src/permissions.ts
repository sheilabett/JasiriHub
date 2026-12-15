import type { Profile, Role, ServiceKey } from "./api/types";

// What the UI shows and offers. The server is the real authority and re-checks every request;
// this only keeps people from seeing controls (or whole services) that are not theirs.

export interface Capabilities {
  /** Create/edit products, variants and stock. */
  writeCatalogue: boolean;
  writeFaqs: boolean;
  /** Take over, release and reply in WhatsApp conversations. */
  handleConversations: boolean;
  /** Connect or disconnect the business's WhatsApp number. */
  connectWhatsApp: boolean;
  /** Payment methods, delivery zones and pickup locations (payout details: owner only). */
  writeOrderSetup: boolean;
  writeProfile: boolean;
  manageTeam: boolean;
  viewActivity: boolean;
}

export function capabilities(role: Role): Capabilities {
  const owner = role === "owner";
  const writer = role === "owner" || role === "staff";
  return {
    writeCatalogue: writer,
    writeFaqs: writer,
    handleConversations: writer,
    connectWhatsApp: owner,
    writeOrderSetup: owner,
    writeProfile: owner,
    manageTeam: owner,
    viewActivity: owner,
  };
}

export interface RouteDef {
  id: string;
  label: string;
  /** Hash path, no leading "#/". A trailing "/:id" marks a detail route. */
  path: string;
  /** Service the tenant must have been granted. Omitted = core, always available. */
  service?: ServiceKey;
  ownerOnly?: boolean;
  /** Appears in the navigation. */
  nav?: boolean;
  group: "Workspace" | "Services" | "Business" | "Account";
}

export const ROUTES: RouteDef[] = [
  { id: "overview", label: "Overview", path: "overview", nav: true, group: "Workspace" },
  { id: "catalogue", label: "Catalogue", path: "catalogue", service: "catalogue", nav: true, group: "Services" },
  { id: "product", label: "Product", path: "catalogue/:id", service: "catalogue", group: "Services" },
  { id: "conversations", label: "Conversations", path: "conversations", service: "whatsapp_ai", nav: true, group: "Services" },
  { id: "conversation", label: "Conversation", path: "conversations/:id", service: "whatsapp_ai", group: "Services" },
  { id: "faqs", label: "Assistant FAQs", path: "faqs", service: "whatsapp_ai", nav: true, group: "Services" },
  { id: "whatsapp", label: "WhatsApp number", path: "whatsapp", service: "whatsapp_ai", nav: true, group: "Services" },
  { id: "payment-methods", label: "Payment methods", path: "payment-methods", service: "orders", nav: true, group: "Services" },
  { id: "delivery-zones", label: "Delivery zones", path: "delivery-zones", service: "orders", nav: true, group: "Services" },
  { id: "locations", label: "Pickup locations", path: "locations", service: "orders", nav: true, group: "Services" },
  { id: "profile", label: "Business profile", path: "profile", nav: true, group: "Business" },
  { id: "team", label: "Team", path: "team", ownerOnly: true, nav: true, group: "Business" },
  { id: "activity", label: "Activity", path: "activity", ownerOnly: true, nav: true, group: "Business" },
  { id: "security", label: "Security", path: "security", nav: true, group: "Account" },
];

export type Access = "ok" | "service_missing" | "role_missing";

type Gate = Pick<Profile, "role" | "services">;

export function routeAccess(route: RouteDef, profile: Gate): Access {
  if (route.service && !profile.services.some((s) => s.key === route.service)) return "service_missing";
  if (route.ownerOnly && profile.role !== "owner") return "role_missing";
  return "ok";
}

/** Navigation entries this person may see, in display order. Nothing about other services is listed. */
export function buildNav(profile: Gate): RouteDef[] {
  return ROUTES.filter((r) => r.nav && routeAccess(r, profile) === "ok");
}

export interface ResolvedRoute {
  route: RouteDef | null;
  params: Record<string, string>;
}

export function resolveRoute(path: string): ResolvedRoute {
  const clean = path.replace(/^#?\/?/, "").replace(/\/+$/, "") || "overview";
  const parts = clean.split("/");
  for (const route of ROUTES) {
    const pattern = route.path.split("/");
    if (pattern.length !== parts.length) continue;
    const params: Record<string, string> = {};
    const match = pattern.every((segment, i) => {
      if (segment.startsWith(":")) {
        params[segment.slice(1)] = decodeURIComponent(parts[i] ?? "");
        return true;
      }
      return segment === parts[i];
    });
    if (match) return { route, params };
  }
  return { route: null, params: {} };
}
