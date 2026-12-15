import { href } from "../router";
import { PageHeader } from "../components/ui";

export function NotAvailable({ reason }: { reason: "service_missing" | "role_missing" | "unknown" }) {
  const text = {
    service_missing: "This part of JasiriHub is not available for your business.",
    role_missing: "This page is only available to your business owner.",
    unknown: "We could not find that page.",
  }[reason];
  return (
    <>
      <PageHeader title="Not available" />
      <p>{text}</p>
      <p>
        <a href={href("overview")}>Back to overview</a>
      </p>
    </>
  );
}
