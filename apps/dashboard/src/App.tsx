import { useMemo } from "react";
import type { TokenStore } from "./api/client";
import { SessionProvider, useAuthed, useSession } from "./auth/session";
import { createLocalTokenStore } from "./auth/storage";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { config } from "./config";
import { resolveRoute, routeAccess } from "./permissions";
import { useHashPath } from "./router";
import { AcceptInvitePage, inviteTokenFromPath } from "./pages/AcceptInvite";
import { AccountRestricted } from "./pages/AccountRestricted";
import { ActivityPage } from "./pages/Activity";
import { SignupPage } from "./pages/Signup";
import { CataloguePage } from "./pages/Catalogue";
import { DeliveryZonesPage, LocationsPage } from "./pages/OrderSetup";
import { ConversationPage, ConversationsPage } from "./pages/Conversations";
import { FaqsPage } from "./pages/Faqs";
import { ForcePasswordChange } from "./pages/ForcePasswordChange";
import { NotAvailable } from "./pages/NotAvailable";
import PlatformApp, { isPlatformPath } from "./platform/PlatformApp";
import { Overview } from "./pages/Overview";
import { PaymentMethodsPage } from "./pages/PaymentMethods";
import { ProductDetailPage } from "./pages/ProductDetail";
import { WhatsAppPage } from "./pages/WhatsApp";
import { ProfilePage } from "./pages/Profile";
import { SecurityPage } from "./pages/Security";
import { SignIn } from "./pages/SignIn";
import { TeamPage } from "./pages/Team";

function NotConnected() {
  return (
    <main className="auth-screen">
      <div className="auth-card">
        <p className="brand-mark">JasiriHub</p>
        <h1>Dashboard not connected</h1>
        <p>
          This dashboard has not been connected to the JasiriHub service yet, so sign-in is unavailable. If you run
          this site, set <code>VITE_API_BASE_URL</code> and rebuild.
        </p>
      </div>
    </main>
  );
}

function Shell() {
  const { profile } = useAuthed();
  const [path] = useHashPath();
  const { route, params } = resolveRoute(path);

  if (route === null) {
    return (
      <Layout activeId={null}>
        <NotAvailable reason="unknown" />
      </Layout>
    );
  }
  const access = routeAccess(route, profile);
  if (access !== "ok") {
    return (
      <Layout activeId={null}>
        <NotAvailable reason={access} />
      </Layout>
    );
  }

  let page;
  switch (route.id) {
    case "overview": page = <Overview />; break;
    case "catalogue": page = <CataloguePage />; break;
    case "product": page = <ProductDetailPage id={params.id ?? ""} key={params.id} />; break;
    case "conversations": page = <ConversationsPage />; break;
    case "conversation": page = <ConversationPage id={params.id ?? ""} key={params.id} />; break;
    case "faqs": page = <FaqsPage />; break;
    case "whatsapp": page = <WhatsAppPage />; break;
    case "payment-methods": page = <PaymentMethodsPage />; break;
    case "delivery-zones": page = <DeliveryZonesPage />; break;
    case "locations": page = <LocationsPage />; break;
    case "profile": page = <ProfilePage />; break;
    case "team": page = <TeamPage />; break;
    case "activity": page = <ActivityPage />; break;
    case "security": page = <SecurityPage />; break;
    default: page = <NotAvailable reason="unknown" />;
  }
  return <Layout activeId={route.id}>{page}</Layout>;
}

function Gate() {
  const { state } = useSession();
  if (state.status === "loading") {
    return (
      <main className="auth-screen">
        <Loading label="Loading your workspace…" />
      </main>
    );
  }
  if (state.status === "anonymous" || state.status === "mfa") return <SignIn />;
  if (state.profile.must_change_password) return <ForcePasswordChange />;
  if (state.profile.subscription?.restriction) return <AccountRestricted />;
  return <Shell />;
}

export interface AppProps {
  baseUrl?: string;
  store?: TokenStore;
  fetchImpl?: typeof fetch;
}

export default function App({ baseUrl = config.apiBaseUrl, store, fetchImpl }: AppProps) {
  const tokenStore = useMemo(() => store ?? createLocalTokenStore(), [store]);
  const [path] = useHashPath();
  if (!baseUrl) return <NotConnected />;
  // Public signup needs no session either.
  if (path === "signup" || path === "signup/") {
    return <SignupPage baseUrl={baseUrl} {...(fetchImpl ? { fetchImpl } : {})} />;
  }
  // An owner opening their invitation link has no session yet: show the set-password page before anything else.
  const inviteToken = inviteTokenFromPath(path);
  if (inviteToken) return <AcceptInvitePage token={inviteToken} baseUrl={baseUrl} {...(fetchImpl ? { fetchImpl } : {})} />;
  // The platform console has its own client and in-memory session; it never touches the tenant token store.
  if (isPlatformPath(path)) return <PlatformApp baseUrl={baseUrl} {...(fetchImpl ? { fetchImpl } : {})} />;
  return (
    <SessionProvider baseUrl={baseUrl} store={tokenStore} fetchImpl={fetchImpl}>
      <Gate />
    </SessionProvider>
  );
}
