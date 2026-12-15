import { useState } from "react";
import { useLoad } from "../hooks";
import { Empty, ErrorNotice, Loading, PageHeader, SelectField } from "../components/ui";
import { formatDateTime, titleCase } from "../format";
import { usePlatform } from "./context";

function detail(after: Record<string, unknown> | null): string {
  if (!after) return "";
  return Object.entries(after)
    .map(([key, value]) => `${key}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`)
    .join(" · ");
}

export function AuditPage() {
  const { api } = usePlatform();
  const [tenantId, setTenantId] = useState("");
  const tenants = useLoad(() => api.tenants(""), [api]);
  const load = useLoad(() => api.audit(tenantId), [api, tenantId]);

  return (
    <>
      <PageHeader title="Platform audit" intro="Actions taken by platform administrators, newest first." />
      <div className="toolbar">
        <SelectField label="Business" value={tenantId} onChange={(e) => setTenantId(e.target.value)}>
          <option value="">All businesses</option>
          {tenants.data?.items.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </SelectField>
      </div>
      {load.loading && !load.data ? <Loading /> : null}
      <ErrorNotice error={load.error} />
      {load.data && load.data.items.length === 0 ? <Empty title="No platform actions recorded yet" /> : null}
      {load.data && load.data.items.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Platform audit log</caption>
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Business</th>
                <th scope="col">Action</th>
                <th scope="col">Done by</th>
              </tr>
            </thead>
            <tbody>
              {load.data.items.map((item) => (
                <tr key={item.id}>
                  <td>{formatDateTime(item.created_at)}</td>
                  <td>{item.tenant_name ?? "Platform"}</td>
                  <td>
                    {titleCase(item.action.replace(/^platform\./, ""))}
                    {item.after ? <small className="block">{detail(item.after)}</small> : null}
                  </td>
                  <td>{item.actor ?? "Command line"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}
