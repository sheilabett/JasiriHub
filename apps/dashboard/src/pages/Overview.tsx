import { useAuthed } from "../auth/session";
import { Badge, Notice, PageHeader } from "../components/ui";
import { ROLE_LABEL } from "../format";
import { href } from "../router";
import { ROUTES } from "../permissions";
import type { ServiceKey } from "../api/types";

const SERVICE_LINK: Partial<Record<ServiceKey, string>> = {
  catalogue: "catalogue",
  whatsapp_ai: "faqs",
  orders: "payment-methods",
};

export function Overview() {
  const { profile } = useAuthed();
  const mfaNudge = profile.role === "owner" && !profile.user.mfa_enabled;
  return (
    <>
      <PageHeader
        title={`Welcome, ${profile.user.name}`}
        intro={`You are signed in to ${profile.tenant.name} as ${ROLE_LABEL[profile.role]}.`}
      />
      {mfaNudge ? (
        <Notice kind="warning">
          Protect your business: turn on two-step verification for your account.{" "}
          <a href={href("security")}>Set it up in Security</a>.
        </Notice>
      ) : null}
      <h2 className="section-title">Your services</h2>
      {profile.services.length === 0 ? (
        <p className="empty">No services have been enabled for your business yet. Contact JasiriHub support.</p>
      ) : (
        <ul className="cards">
          {profile.services.map((service) => {
            const target = SERVICE_LINK[service.key];
            const route = ROUTES.find((r) => r.path === target);
            return (
              <li className="card" key={service.key}>
                <h3>{service.label}</h3>
                <p>{service.description}</p>
                {service.available && route ? (
                  <a href={href(route.path)}>Open {route.label.toLowerCase()}</a>
                ) : (
                  <Badge tone="off">Coming soon</Badge>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}
